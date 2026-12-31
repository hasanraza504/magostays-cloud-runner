import importlib.util
import json
import os
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

loader = SourceFileLoader("cloud_runner_cache_test", str(Path(__file__).resolve().parents[1] / "cloud-run"))
spec = importlib.util.spec_from_loader(loader.name, loader)
cloud = importlib.util.module_from_spec(spec)
loader.exec_module(cloud)


class CacheBehaviorTests(unittest.TestCase):
    def run_job(self, mirror):
        calls = []

        def fake_gh(args, *unused, **kwargs):
            calls.append(args)
            if args[:2] == ["workflow", "run"]:
                self.correlation = next(arg for arg in args if arg.startswith("correlation=")).split("=", 1)[1]
                return SimpleNamespace(returncode=0, stdout="")
            if args[:2] == ["run", "list"]:
                return SimpleNamespace(returncode=0, stdout=json.dumps([{"databaseId": 1, "displayTitle": self.correlation}]))
            if args[:2] == ["run", "view"]:
                return SimpleNamespace(returncode=0, stdout=json.dumps({"status": "completed", "conclusion": "success", "jobs": []}))
            raise AssertionError(args)

        args = SimpleNamespace(runner=None, ref="abc", repo="Private/repo", dir=None, shards=1,
                               args=[], recipe="vitest", os="ubuntu-latest", node="auto",
                               timeout=5, no_cache=False, out="/tmp/synthetic", logs=False,
                               json=False, artifact=[], reports_only=False)
        summary = {"shards": [{"shard": 1, "exit": 0}], "failed_tests": [], "tests": {"total": 1, "failed": 0}, "type_errors": None}
        env = {"CLOUD_RUN_MIRROR_CACHE": "1"} if mirror else {}
        with mock.patch.dict(os.environ, env, clear=True), \
             mock.patch.object(cloud, "runner_config", return_value={"harness": "public/runner", "gh_user": "user"}), \
             mock.patch.object(cloud, "gh", side_effect=fake_gh), \
             mock.patch.object(cloud, "poll_run", return_value={"status": "completed", "conclusion": "success"}), \
             mock.patch.object(cloud, "cache_push") as push, \
             mock.patch.object(cloud, "cache_pull") as pull, \
             mock.patch.object(cloud, "collect_results", return_value={}), \
             mock.patch.object(cloud, "summarize", return_value=summary):
            with self.assertRaises(SystemExit) as exit_status:
                with mock.patch.object(cloud, "remember_run"), mock.patch.object(cloud, "drop_old_snapshots"), mock.patch.object(cloud, "refresh_accounts"):
                    cloud.cmd_run(args)
        self.assertEqual(exit_status.exception.code, 0)
        self.assertIn("cache=on", calls[0])
        self.assertEqual(push.call_count, int(mirror))
        self.assertEqual(pull.call_count, int(mirror))

    def test_default_keeps_cache_on_github_without_local_mirroring(self):
        self.run_job(False)

    def test_local_mirror_is_available_when_explicitly_enabled(self):
        self.run_job(True)


if __name__ == "__main__":
    unittest.main()
