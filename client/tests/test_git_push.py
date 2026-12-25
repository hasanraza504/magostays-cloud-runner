import base64
import contextlib
import http.server
import importlib.util
from importlib.machinery import SourceFileLoader
import io
import os
import stat
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
loader = SourceFileLoader('cloud_run_under_test', str(ROOT / 'cloud-run'))
spec = importlib.util.spec_from_loader(loader.name, loader)
cloud = importlib.util.module_from_spec(spec)
loader.exec_module(cloud)

_cache = tempfile.TemporaryDirectory()


def setUpModule():
    mock.patch.object(cloud, 'SNAPSHOTS', _cache.name).start()


def tearDownModule():
    mock.patch.stopall()
    _cache.cleanup()


class GitPushCredentialTests(unittest.TestCase):
    def test_push_and_cleanup_do_not_put_credential_in_command_line(self):
        credential = 'SYNTHETIC_SECRET_DO_NOT_USE'
        seen = []
        real_run = subprocess.run
        def fake_run(args, **kwargs):
            self.assertNotIn(credential, ' '.join(args))
            env = kwargs['env']
            self.assertNotIn(credential, str(env))
            secret = Path(env['CLOUD_RUN_GIT_SECRET_PATH'])
            self.assertEqual(secret.read_text().strip(), credential)
            self.assertEqual(stat.S_IMODE(secret.stat().st_mode), 0o600)
            helper = Path(env['GIT_ASKPASS'])
            self.assertEqual(stat.S_IMODE(helper.stat().st_mode), 0o700)
            self.assertNotIn(credential, helper.read_text())
            supplied = real_run([str(helper), 'Password for https://github.com'], env=env, capture_output=True, text=True, check=True)
            self.assertEqual(supplied.stdout.strip(), credential)
            self.assertEqual(env['GIT_TERMINAL_PROMPT'], '0')
            seen.append((args, helper))
            return subprocess.CompletedProcess(args, 0, '', '')
        with tempfile.TemporaryDirectory() as worktree, \
             mock.patch.object(cloud, 'token', return_value=credential), \
             mock.patch.object(cloud.subprocess, 'run', side_effect=fake_run):
            cloud.git_push(worktree, 'Org/repo', 'abc:refs/cloud-runner/test', 'test-user')
            cloud.git_push(worktree, 'Org/repo', ':refs/cloud-runner/test', 'test-user', check=False)
        self.assertEqual(len(seen), 2)
        self.assertTrue(all(not path.exists() for _, path in seen))

    def test_real_git_uses_askpass_without_exposing_credential_in_argv(self):
        credential = 'SYNTHETIC_SECRET_DO_NOT_USE'
        auth = []
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                header = self.headers.get('Authorization')
                if not header:
                    self.send_response(401)
                    self.send_header('WWW-Authenticate', 'Basic realm="synthetic"')
                else:
                    auth.append(header)
                    self.send_response(403)
                self.end_headers()
            def log_message(self, *args):
                pass
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        real_run = subprocess.run
        with tempfile.TemporaryDirectory() as worktree:
            real_run(['git', 'init', '-q', worktree], check=True, capture_output=True)
            real_run(['git', '-C', worktree, '-c', 'user.name=Synthetic', '-c', 'user.email=none@example.test',
                      'commit', '-q', '--allow-empty', '-m', 'synthetic'], check=True, capture_output=True)
            def local_git(args, **kwargs):
                self.assertNotIn(credential, ' '.join(args))
                rewrite = f'url.http://127.0.0.1:{server.server_port}/.insteadOf=https://x-access-token@github.com/'
                local_args = args[:5] + ['-c', rewrite] + args[5:]
                kwargs['env']['NO_PROXY'] = '127.0.0.1'
                kwargs['env']['no_proxy'] = '127.0.0.1'
                return real_run(local_args, **kwargs)
            with mock.patch.object(cloud, 'token', return_value=credential), \
                 mock.patch.object(cloud.subprocess, 'run', side_effect=local_git):
                self.assertFalse(cloud.git_push(worktree, 'Org/repo', 'HEAD:refs/cloud-runner/test', 'test-user', check=False))
        self.assertEqual(len(auth), 1)
        self.assertEqual(base64.b64decode(auth[0].split(' ', 1)[1]).decode(), 'x-access-token:' + credential)

    def test_failure_redacts_credential_even_if_git_echoes_it(self):
        credential = 'SYNTHETIC_SECRET_DO_NOT_USE'
        error = io.StringIO()
        with tempfile.TemporaryDirectory() as worktree, \
             mock.patch.object(cloud, 'token', return_value=credential), \
             mock.patch.object(cloud.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, '', 'error ' + credential)), \
             contextlib.redirect_stderr(error):
            with self.assertRaises(SystemExit):
                cloud.git_push(worktree, 'Org/repo', 'abc:refs/cloud-runner/test', 'test-user')
        self.assertNotIn(credential, error.getvalue())
        self.assertIn('[redacted]', error.getvalue())

    def test_snapshot_stores_no_credential_in_cleanup_metadata(self):
        def fake_git(_directory, *args, **kwargs):
            if args[:2] == ('rev-parse', 'HEAD'):
                return 'a' * 40
            if args[:2] == ('status', '--porcelain'):
                return ' M tracked'
            if args[0] == 'write-tree':
                return 'b' * 40
            if args[0] == 'commit-tree':
                return 'c' * 40
            return ''
        with tempfile.TemporaryDirectory() as worktree, \
             mock.patch.object(cloud, 'git', side_effect=fake_git), \
             mock.patch.object(cloud, 'gh', return_value=subprocess.CompletedProcess([], 0, '', '')), \
             mock.patch.object(cloud, 'user_with', side_effect=AssertionError('account fallback')), \
             mock.patch.object(cloud, 'git_push') as push:
            ref, cleanup, commit = cloud.snapshot(worktree, 'Org/repo', 'test', 'test-user')
        self.assertEqual(ref, 'refs/cloud-runner/test')
        self.assertEqual(commit, 'c' * 40)
        self.assertEqual(cleanup, ('Org/repo', ref, 'test-user'))
        push.assert_called_once_with(worktree, 'Org/repo', f'{commit}:{ref}', 'test-user')

    def test_orbit_snapshot_uses_configured_account_and_identity(self):
        calls = []
        def git(_dir, *args, **kwargs):
            if args[0] == "commit-tree":
                calls.append(kwargs["env"])
            return "dirty"
        with mock.patch.object(cloud, "git", side_effect=git), mock.patch.object(cloud, "git_push") as push:
            _, cleanup, _ = cloud.snapshot(".", "Org/repo", "test", "orbit-sketch")
        self.assertEqual(push.call_args.args[-1], "orbit-sketch")
        self.assertEqual(cleanup[-1], "orbit-sketch")
        for role in ("AUTHOR", "COMMITTER"):
            self.assertEqual(calls[0][f"GIT_{role}_NAME"], "Orbit")
            self.assertEqual(calls[0][f"GIT_{role}_EMAIL"], cloud.ORBIT_IDENTITY[1])

    def test_clean_commit_uses_only_configured_reader(self):
        with mock.patch.object(cloud, "git", side_effect=["a"*40, ""]), mock.patch.object(
                cloud, "gh", return_value=subprocess.CompletedProcess([], 0)) as api:
            self.assertEqual(cloud.snapshot(".", "Org/repo", "id", "reader"), ("a"*40, None, None))
            self.assertEqual(api.call_args.args[1], "reader")

    def test_deploy_poll_interval(self):
        for override, expected in [("", 5), ("0", 5), ("6", 6), ("nan", 5), ("bad", 5)]:
            with mock.patch.dict(os.environ, CLOUD_RUN_POLL_SECONDS=override):
                self.assertEqual(cloud.poll_seconds(True), expected)

if __name__ == '__main__':
    unittest.main()
