"""cloud-runners: an account gets work only when it is complete, and loses its access when it is removed."""
import argparse
import base64
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path
from unittest import mock

loader = SourceFileLoader("cloud_runners", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cloud-runners"))
manage = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(manage)


class ManageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.events = []
        self.cfg = {"default": "m", "pool": ["m", "m-2"], "hosts": ["h1"], "runners": {
            "m": {"harness": "one/runner", "gh_user": "one", "key": "K", "env_recipient": "e1", "keep": 4},
            "m-2": {"harness": "two/runner", "gh_user": "two", "key": "K", "env_recipient": "e2", "jobs": 5},
            "own": {"harness": "x/own", "gh_user": "x", "key": "P"}}}
        (self.dir / "runners.json").write_text(json.dumps(self.cfg))
        for name in ("m-2-env.agekey", "m-2-cache.agekey"):
            (self.dir / name).write_text("secret")
        for p in (mock.patch.object(manage, "CONFIG", self.dir / "runners.json"), mock.patch.object(manage, "KEYS", self.dir),
                  mock.patch.object(manage.run, "LIVE_PEOPLE", str(self.dir / "ssh_keys")),
                  mock.patch.object(manage, "signed_in", lambda u: u != "three")):
            p.start()
            self.addCleanup(p.stop)

    def saved(self):
        return json.loads((self.dir / "runners.json").read_text())

    def quiet(self, f, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                return f(*args), out.getvalue()
            except SystemExit as e:
                return e.code, out.getvalue()

    def removing(self, jobs=0, sync=(), deleted=True):
        def api(path, user, jq=None, method=None):
            if method:
                self.events.append(path)
                return "" if deleted else None
            return "7"
        now = mock.Mock(side_effect=jobs) if isinstance(jobs, Exception) else mock.Mock(return_value={"jobs": jobs})
        return (mock.patch.object(manage, "api", api), mock.patch.object(manage, "sources", lambda c: ({"SRC_KEY_O_A": "O/a"}, set())),
                mock.patch.object(manage, "secrets", lambda r: {"SRC_KEY_O_A"}), mock.patch.object(manage, "cmd_sync", lambda c, quiet=False: list(sync)),
                mock.patch.object(manage.run, "user_with", lambda *a: "boss"), mock.patch.object(manage.run, "account_now", now),
                mock.patch.object(manage.run, "gh", lambda args, *a, **k: self.events.append(" ".join(args[:3])) or subprocess.CompletedProcess([], 0, "", "")))

    def remove(self, force=False, dry=False, name="m-2", **how):
        with contextlib.ExitStack() as s:
            for p in self.removing(**how):
                s.enter_context(p)
            return self.quiet(manage.cmd_remove, manage.load(), argparse.Namespace(name=name, dry_run=dry, force=force))

    def test_remove_takes_all_access_back(self):
        self.assertEqual(self.remove(name="two")[0], 0)
        self.assertEqual(self.events, ["repos/O/a/keys/7", "secret delete SRC_KEY_O_A", "api -X PUT"])
        cfg = self.saved()
        self.assertEqual((cfg["pool"], cfg["managed"], sorted(cfg["runners"])), (["m"], ["m"], ["m", "own"]))
        self.assertEqual(list(self.dir.glob("m-2*")), [])

    def test_remove_waits_for_jobs_and_machines_and_can_be_repeated(self):
        for how in ({"jobs": 2}, {"sync": ["h1"]}, {"jobs": OSError("403")}):
            self.assertEqual(self.remove(**how)[0], 1)
            self.assertEqual((self.events, self.saved()["pool"], "m-2" in self.saved()["runners"]), ([], ["m"], True))
        self.assertEqual(self.remove(deleted=False)[0], 1)
        self.assertIn("m-2", self.saved()["runners"])
        self.assertTrue((self.dir / "m-2-env.agekey").exists())
        self.assertEqual(self.remove(jobs=OSError("suspended"), force=True)[0], 0)

    def test_the_default_stays_and_a_dry_run_changes_nothing(self):
        before = self.saved()
        self.assertEqual(self.remove(name="m")[0], 2)
        self.assertEqual(self.remove(dry=True)[0], 0)
        self.assertEqual(self.remove(name="own")[0], 2)
        self.assertEqual((self.saved(), self.events), (before, []))

    def test_a_machine_takes_the_list_and_keeps_what_is_its_own(self):
        cfg = manage.load()
        cfg["runners"]["m-3"] = {"harness": "three/runner", "gh_user": "three", "key": "K3", "env_recipient": "e3"}
        cfg["managed"] = cfg["pool"] = ["m", "m-3"]
        body = json.loads(json.dumps(manage.shared(cfg)))
        self.assertNotIn("key", body["runners"]["m"])
        mine = {"default": "m", "manager": "boss", "pool": ["m", "m-2"], "runners": {
            "m": {"harness": "one/runner", "gh_user": "one", "key": "MY", "jobs": 3, "live": {"via": "boss"}},
            "m-2": self.cfg["runners"]["m-2"], "own": self.cfg["runners"]["own"]}}
        (self.dir / "runners.json").write_text(json.dumps(mine))
        with mock.patch.object(manage, "save", lambda p, t, mode=0o600, real=manage.save: str(p).startswith("/usr") or real(p, t, mode)):
            _, out = self.quiet(manage.apply, body)
        got = self.saved()
        self.assertEqual((sorted(got["runners"]), got["pool"], got["managed"], got["manager"]), (["m", "m-3", "own"], ["m"], ["m", "m-3"], "boss"))
        self.assertEqual(got["runners"]["m-3"], {"harness": "three/runner", "gh_user": "three", "env_recipient": "e3", "key": "MY", "live": {"via": "boss"}})
        self.assertNotIn("jobs", got["runners"]["m"])
        self.assertEqual(json.loads(out), {"pool": ["m"], "no_login": ["three"]})

    def test_the_manager_does_not_take_a_list(self):
        self.assertEqual(self.quiet(manage.apply, manage.shared(manage.load()))[0], 2)

    def test_a_new_account_gets_no_work_until_its_test_run_passed(self):
        add = argparse.Namespace(login="new", jobs=None, keep=None, token_stdin=False)
        for problems, code, pooled in ((["x"], 0, False), ([], 1, False), ([], 0, True)):
            with mock.patch.object(manage, "api", lambda p, u, jq=None, method=None: "active" if "workflows" in p else "new/runner"), \
                    mock.patch.object(manage, "secrets", lambda r: set()), mock.patch.object(manage, "sources", lambda c: ({"SRC_KEY_O_A": "O/a"}, set())), \
                    mock.patch.object(manage, "public", lambda k: "age1"), mock.patch.object(manage, "publish", lambda *a: 0), \
                    mock.patch.object(manage, "problems", lambda *a: problems), mock.patch.object(manage, "cmd_sync", lambda c, quiet=False: []), \
                    mock.patch.object(manage.run, "gh", lambda *a, **k: subprocess.CompletedProcess([], 0, "", "")), \
                    mock.patch.object(manage.run, "user_with", lambda *a: "one"), mock.patch.object(manage.run, "add_source", lambda *a: None), \
                    mock.patch.object(manage, "sh", lambda *a, **k: subprocess.CompletedProcess([], code, "", "")):
                self.quiet(manage.cmd_add, manage.load(), add)
            cfg = self.saved()
            self.assertEqual(("m-3" in cfg["pool"], "m-3" in cfg["managed"], "m-4" in cfg["runners"]), (pooled, True, False))
        self.assertEqual((self.dir / "m-3-env.agekey").stat().st_mode & 0o777, 0o600)

    def test_keys(self):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(self.dir / "id")], check=True)
        pub = (self.dir / "id.pub").read_text()

        def keys(action, name=None, text=""):
            with mock.patch("sys.stdin", io.StringIO(text)):
                return self.quiet(manage.cmd_keys, {}, argparse.Namespace(action=action, name=name))
        self.assertEqual(keys("add", "mac", pub)[0], 0)
        self.assertEqual(manage.run.live_people(), [" ".join(pub.split()[:2]) + " mac"])
        for bad in ((self.dir / "id").read_text(), 'command="x" ' + pub, "ssh-ed25519 AAAA"):
            self.assertEqual(keys("add", "bad", bad)[0], 2)
        self.assertIn("SHA256:", keys("list")[1])
        self.assertEqual((keys("remove", "mac")[0], keys("remove", "mac")[0], manage.run.live_people()), (0, 2, []))

    def test_the_bootstrap_runs_the_sent_program(self):
        ran = []
        real = subprocess.run
        body = {"programs": {"cloud-run": "", "cloud-runners": base64.b64encode(b"import sys; print(sys.argv[1], len(sys.stdin.read()) > 9)").decode()}}
        with mock.patch.object(manage, "sh", lambda cmd, **k: ran.append(cmd) or real(["sh", "-c", cmd[-1]], capture_output=True, text=True, **k)):
            r = manage.push("h1", json.dumps(body))
        self.assertEqual((r.stdout, r.returncode), ("apply True\n", 0), r.stderr)

    def test_a_repair_leaves_a_paused_account_paused(self):
        cfg = manage.load()
        cfg["managed"], cfg["pool"] = ["m", "m-2"], ["m"]
        manage.store(cfg)
        done = []
        with mock.patch.object(manage, "model", lambda c: ("sha", set())), mock.patch.object(manage, "cmd_sync", lambda c: done.append("sync")), \
                mock.patch.object(manage, "publish", lambda c, r: done.append(len(r))), \
                mock.patch.object(manage, "problems", lambda c, n, *w: ["its harness is old", "secret X is missing"] if n == "m-2" else []), \
                mock.patch.object(manage, "cmd_add", lambda c, a, work: done.append((a.login, work)) or manage.die("no")):
            self.quiet(manage.fix, cfg)
        self.assertEqual(done, [2, ("two", False), "sync"])

    def test_the_most_at_once(self):
        self.assertEqual(manage.peak([(0, 10, 0), (5, 15, 1), (10, 20, 2), (12, None, 0)], 30), (3, 12))
        self.assertIn("3 jobs, at most 2 at once", manage.summary([(0, 10, 0), (5, 15, 1), (10, 20, 60)], 30))
        self.assertEqual(manage.summary([], 1), "no jobs")

    def test_usage_keeps_finished_runs_and_leaves_requests_for_others(self):
        asked, left = [], [5000]
        job = json.dumps({"created_at": "2026-12-25T10:00:00Z", "started_at": "2026-12-25T10:00:05Z", "completed_at": "2026-12-25T10:01:00Z"})

        def api(path, user, jq=None, method=None):
            asked.append(path)
            if path == "rate_limit":
                return str(left[0])
            if path.startswith("users/"):
                return f"{user}/runner"
            return job if "/jobs" in path else f"{user}/runner {user}1 completed\n{user}/runner {user}2 in_progress"
        (self.dir / "c").mkdir()
        with mock.patch.object(manage, "api", api), mock.patch.object(manage.run, "ROOM_FILE", str(self.dir / "c" / "room.json")):
            code, out = self.quiet(manage.cmd_usage, manage.load(), 4)
            self.assertEqual((code, sum("/jobs" in x for x in asked)), (0, 4))
            self.assertIn("4 jobs, at most 4 at once", out)
            asked.clear()
            self.quiet(manage.cmd_usage, manage.load(), 4)
            self.assertEqual(sum("/jobs" in x for x in asked), 2)
            left[0] = manage.SPARE
            asked.clear()
            code, out = self.quiet(manage.cmd_usage, manage.load(), 4)
            self.assertEqual((code, sum("/jobs" in x for x in asked)), (1, 0))
            self.assertIn("1 run(s) not counted", out)

    def test_a_capacity_test_raises_the_limit_only(self):
        job = lambda i: {"created_at": "2026-12-25T10:00:00Z", "started_at": f"2026-12-25T10:00:0{i}Z", "completed_at": "2026-12-25T10:01:00Z"}  # noqa: E731
        for jobs, busy, code, limit in ((8, 1, 1, 5), (8, 0, 0, 8), (3, 0, 0, 8)):
            with mock.patch.object(manage.run, "account_now", lambda r, s: {"jobs": busy}), mock.patch.object(manage, "cmd_sync", lambda c: []), \
                    mock.patch.object(manage, "sh", lambda *a, **k: subprocess.CompletedProcess([], 0, "", "https://github.com/two/runner/actions/runs/7")), \
                    mock.patch.object(manage.run, "jobs_of", lambda r, i: [job(x) for x in range(jobs)]):
                self.assertEqual(self.quiet(manage.cmd_test, manage.load(), argparse.Namespace(name="two", jobs=20, force=False))[0], code)
            self.assertEqual(self.saved()["runners"]["m-2"]["jobs"], limit)


if __name__ == "__main__":
    unittest.main()
