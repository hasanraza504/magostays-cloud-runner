"""Following runs: found by any of their names on any account, waited for, and never confused with another."""
import argparse
import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from unittest import mock

loader = SourceFileLoader("cloud_run", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cloud-run"))
client = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(client)
RUN = {"display_title": "20261225-101010-abcdef", "id": 51000000001, "status": "in_progress", "conclusion": None,
       "created_at": "2026-12-25T10:10:12Z", "html_url": "https://github.com/two/runner/actions/runs/51000000001"}
JOBS = [{"name": "shard 1", "status": "in_progress", "conclusion": None, "created_at": "2026-12-25T10:10:12Z", "started_at": "2026-12-25T10:10:20Z", "completed_at": None},
        {"name": "shard 2", "status": "queued", "conclusion": None, "created_at": "2026-12-25T10:10:12Z", "started_at": "2026-12-25T10:10:12Z", "completed_at": None}]


class RunsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        config = os.path.join(tmp.name, "runners.json")
        with open(config, "w") as f:
            json.dump({"default": "one", "pool": ["one"], "runners": {n: {"harness": f"{n}/runner", "gh_user": n, "key": "k"} for n in ("one", "two", "off")}}, f)
        self.run, self.asked = dict(RUN), []
        for p in (mock.patch.object(client, "CONFIG", config), mock.patch.object(client, "HISTORY", os.path.join(tmp.name, "c", "history.jsonl")),
                  mock.patch.object(client, "gh_users", lambda: ["one", "two"]), mock.patch.object(client, "ask", self.ask)):
            p.start()
            self.addCleanup(p.stop)

    def ask(self, r, path):
        self.asked.append((r["harness"], path))
        if path.endswith("/jobs?per_page=100"):
            return {"jobs": JOBS}
        if "?" not in path:
            return self.run
        mine = r["harness"] == "two/runner" and ("status=" not in path or f"status={self.run['status']}" in path)
        return {"workflow_runs": [self.run] if mine else []}

    def out(self, f, **a):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            return f(argparse.Namespace(**a)), out.getvalue()

    def test_a_run_is_found_by_every_name_also_on_a_paused_account(self):
        for name in ("abcdef", "20261225-101010-abcdef", RUN["html_url"]):
            r, number = client.runner_of(name)
            self.assertEqual((r["harness"], number), ("two/runner", "51000000001"))
        self.assertNotIn("off/runner", [h for h, _ in self.asked])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            client.runner_of("123456")

    def test_a_run_started_here_is_found_without_a_request(self):
        client.remember_run(rid=RUN["display_title"], run=7, harness="one/runner", repo="o/r", recipe="jest", task="9")
        r, number = client.runner_of("abcdef")
        self.assertEqual((r["harness"], number, self.asked), ("one/runner", "7", []))

    def test_the_list(self):
        self.assertIn("(started on another machine)", self.out(client.cmd_runs, word="", recent=0, json=False)[1])
        client.remember_run(rid=RUN["display_title"], run=RUN["id"], harness="two/runner", repo="o/r", recipe="jest", task="9")
        code, text = self.out(client.cmd_runs, word="", recent=0, json=False)
        self.assertEqual(code, 0)
        self.assertRegex(text, r"abcdef +two +in_progress .*1 running, 1 waiting +o/r jest \(task #9\)\n1 active")
        self.assertEqual(self.out(client.cmd_runs, word="nothing", recent=0, json=False)[1], "0 active\n")
        self.assertEqual(json.loads(self.out(client.cmd_runs, word="O/R", recent=0, json=True)[1])[0]["waiting"], 1)
        with mock.patch.object(client, "ask", lambda r, p: None):
            self.assertEqual(self.out(client.cmd_runs, word="", recent=0, json=False)[0], 1)

    def test_wait_says_how_it_ended(self):
        def poll(r, run_id, cached):
            return self.run
        with mock.patch.object(client, "poll_run", poll), mock.patch.object(client.time, "sleep"):
            self.assertEqual(self.out(client.cmd_wait, run_id=["abcdef"], minutes=0)[0], 124)
            for end, code in (("success", 0), ("failure", 1), ("cancelled", 1)):
                self.run.update(status="completed", conclusion=end)
                got, text = self.out(client.cmd_wait, run_id=["abcdef", "abcdef"], minutes=1)
                self.assertEqual((got, "cloud-run logs" in text, text.count("shard 1")), (code, code == 1, 1))


if __name__ == "__main__":
    unittest.main()
