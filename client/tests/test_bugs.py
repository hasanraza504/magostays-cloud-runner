"""Things that went wrong once: lost reports, snapshots left on GitHub, and late or doubled runs."""
import argparse
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
loader = SourceFileLoader("cloud_run", str(ROOT / "client" / "cloud-run"))
client = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(client)


class ArchiveTest(unittest.TestCase):
    def test_refused_outputs_fail_the_shard_and_say_why(self):
        for name, make in (("link", lambda out: (out / "link").symlink_to("/etc")), ("missing", lambda out: None)):
            with self.subTest(name), tempfile.TemporaryDirectory() as t:
                out, tgz = Path(t, "out"), Path(t, "r.tgz")
                out.mkdir()
                (out / "meta.json").write_text('{"shard":1,"exit":0}')
                make(out)
                p = subprocess.run([sys.executable, str(ROOT / "lib/result_archive.py"), str(out), str(tgz), "" if name == "link" else '["app.tgz"]'])
                self.assertEqual(p.returncode, 1)
                with tarfile.open(tgz) as tar:
                    self.assertEqual(tar.getnames(), ["meta.json"])
                    meta = json.load(tar.extractfile("meta.json"))
                self.assertEqual((meta["exit"], bool(meta["error"])), (1, True))


class RunTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp, self.calls = Path(tmp.name), []
        self.appear = 0      # listings before the run is seen
        self.delete = (0, "")
        self.answers = []    # what GitHub says to each request to start a run; nothing left means it accepts
        self.late = []
        self.report = {"tests": {"total": 3, "failed": 0}, "type_errors": None, "failed_tests": []}
        for p in (mock.patch.object(client, "SNAPSHOTS", str(self.tmp / "snapshots")), mock.patch.object(client, "HISTORY", str(self.tmp / "h")),
                  mock.patch.object(client, "refresh_accounts"), mock.patch.object(client, "gh", self.gh), mock.patch.object(client.time, "sleep"),
                  mock.patch.object(client, "runner_config", lambda n: {"harness": "o/h", "gh_user": "u", "key": "k", "name": "m"}),
                  mock.patch.object(client, "pick_runner", lambda *a: {"harness": "o/h", "gh_user": "u", "key": "k", "name": "m"}),
                  mock.patch.object(client, "REDISPATCH_SECONDS", -1), mock.patch.object(client, "source_user", lambda *a: "u"),
                  mock.patch.object(client, "poll_run", lambda *a: self.poll()), mock.patch.object(client, "ask", lambda r, p: {"workflow_runs": self.late}),
                  mock.patch.object(client, "collect_results", lambda *a, **k: {}),
                  mock.patch.object(client, "summarize", lambda out, shards: {**self.report, "shards": [{"shard": 1, "exit": 0}]}),
                  mock.patch.object(client, "git_push", lambda d, repo, ref, user, check=True: self.calls.append("push") or True)):
            p.start()
            self.addCleanup(p.stop)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        for c in (["init", "-q"], ["config", "user.name", "t"], ["config", "user.email", "t@t"], ["commit", "-q", "--allow-empty", "-m", "x"]):
            subprocess.run(["git", "-C", str(self.repo), *c], check=True)
        (self.repo / "new").write_text("change")

    def poll(self):
        return {"status": "completed", "conclusion": "success"}

    def gh(self, args, user, check=True, stdin=None):
        out, code = "", 0
        if args[:2] == ["workflow", "run"]:
            self.rid = next(x for x in args if x.startswith("correlation="))[12:]
            self.calls.append("dispatch")
            if self.answers:
                return subprocess.CompletedProcess([], 1, "", self.answers.pop(0))
        elif args[:2] == ["run", "list"]:
            self.appear -= 1
            out = json.dumps([{"databaseId": 5, "displayTitle": self.rid}] if self.appear < 0 else [])
        elif args[:3] == ["api", "-X", "DELETE"]:
            self.calls.append("delete " + args[3])
            return subprocess.CompletedProcess([], self.delete[0], "", self.delete[1])
        elif args[:2] == ["run", "cancel"]:
            self.calls.append("cancel " + args[2])
        return subprocess.CompletedProcess([], code, out, "")

    def go(self, recipe="cmd", **more):
        a = argparse.Namespace(repo="O/r", dir=str(self.repo), ref=None, runner=None, recipe=recipe, shards=1, args=["x"], os="ubuntu-latest", node="auto",
                               timeout=5, no_cache=False, out=str(self.tmp / "out"), logs=False, json=False, artifact=[], reports_only=False)
        vars(a).update(more)
        text = io.StringIO()
        with contextlib.redirect_stdout(text), contextlib.redirect_stderr(text):
            try:
                client.cmd_run(a)
            except SystemExit as e:
                return e.code, text.getvalue()

    def kept(self):
        return sorted(p.name for p in (self.tmp / "snapshots").iterdir())

    def test_the_snapshot_goes_with_the_run_also_without_the_checkout(self):
        self.assertEqual(self.go()[0], 0)
        self.assertEqual((self.calls[-1], self.kept()), (f"delete repos/O/r/git/refs/cloud-runner/{self.rid}", []))

    SERVER_ERROR = "could not create workflow dispatch event: HTTP 500: Failed to run workflow dispatch (https://api.github.com/x)"

    def test_a_server_error_at_the_start_is_tried_again(self):
        self.answers, self.appear = [self.SERVER_ERROR] * 2, 3
        code, text = self.go()
        self.assertEqual((code, self.calls.count("dispatch")), (0, 3), text)
        self.assertIn("GitHub could not confirm the start", text)

    def test_a_run_that_started_despite_the_server_error_is_not_started_twice(self):
        self.answers = [self.SERVER_ERROR]
        code, text = self.go()
        self.assertEqual((code, self.calls.count("dispatch")), (0, 1), text)

    def test_lasting_server_errors_end_the_run(self):
        self.answers, self.appear = [self.SERVER_ERROR] * 99, 999
        code, text = self.go()
        self.assertEqual((code, self.calls.count("dispatch")), (2, 4), text)

    def test_a_refused_start_is_not_tried_again(self):
        self.answers = ["could not create workflow dispatch event: HTTP 422: Unexpected inputs provided"]
        code, text = self.go()
        self.assertEqual((code, self.calls.count("dispatch")), (2, 1), text)
        self.assertIn("HTTP 422", text)

    def test_a_failed_delete_is_done_by_a_later_run(self):
        self.delete = (1, "HTTP 502")
        self.go()
        old = self.kept()
        self.assertEqual(len(old), 1)
        self.delete = (1, "Reference does not exist (HTTP 422)")
        self.go()
        self.assertEqual(self.kept(), old)      # two days are not over
        os.utime(self.tmp / "snapshots" / old[0], (time.time() - 3 * 86400,) * 2)
        self.go()
        self.assertEqual((self.kept(), f"delete repos/O/r/git/refs/cloud-runner/{old[0]}" in self.calls), ([], True))

    def test_a_run_that_goes_on_keeps_its_snapshot(self):
        self.appear = 1000
        code, text = self.go()
        self.assertEqual((code, "cloud-run show" in text, len(self.kept())), (2, True, 1))
        self.assertFalse(any(x.startswith("delete") for x in self.calls))

    def test_a_doubled_run_is_ended(self):
        self.appear = 2
        self.late = [{"display_title": "other", "id": 8, "status": "queued"}]
        with mock.patch.object(client, "poll_run", lambda *a: self.late.extend({"display_title": self.rid, "id": i, "status": s} for i, s in (
                (5, "completed"), (6, "in_progress"), (7, "completed"))) or {"status": "completed", "conclusion": "success"}):
            self.go()
        self.assertEqual((self.calls.count("dispatch"), [x for x in self.calls if x.startswith("cancel")]), (2, ["cancel 6"]))

    def test_vitest_without_a_test_did_not_pass(self):
        self.assertEqual(self.go("vitest")[0], 0)
        self.report["tests"] = {"total": 0, "failed": 0}
        code, text = self.go("vitest")
        self.assertEqual((code, "no test ran" in text), (1, True))
        self.assertEqual(self.go("vitest", args=["--passWithNoTests"])[0], 0)

    def test_windows_is_refused_at_once(self):
        self.assertEqual((self.go(os="windows-latest")[0], self.calls), (2, []))


if __name__ == "__main__":
    unittest.main()
