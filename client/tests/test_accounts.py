"""Which account a run goes to: the freest one that can read the source, and the default whenever that cannot be told."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
loader = SourceFileLoader("cloud_run", os.path.join(HERE, "..", "cloud-run"))
spec = importlib.util.spec_from_loader(loader.name, loader)
client = importlib.util.module_from_spec(spec)
loader.exec_module(client)

REAL_ACCOUNT_NOW = client.account_now
WEB = client.source_secret("Org/web-app")


class AccountsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = os.path.join(tmp.name, "runners.json")
        self.now = {"one": {"jobs": 0, "sources": [WEB]}, "two": {"jobs": 0, "sources": [WEB]}}
        self.asked = []
        self.write(pool=["two", "one"])
        env = {k: v for k, v in os.environ.items() if k != "CLOUD_RUN_HARNESS_REF"}
        for p in (mock.patch.object(client, "CONFIG", self.config), mock.patch.object(client, "ROOM_FILE", os.path.join(tmp.name, "c", "room.json")),
                  mock.patch.object(client, "account_now", self.answer), mock.patch.dict(os.environ, env, clear=True)):
            p.start()
            self.addCleanup(p.stop)

    def write(self, jobs_two=20, **more):
        runners = {n: {"harness": f"{n}/runner", "gh_user": n, "key": "k"} for n in ("one", "two")}
        runners["one"]["keep"], runners["two"]["jobs"] = 4, jobs_two
        with open(self.config, "w") as f:
            json.dump({"default": "one", "runners": runners, **more}, f)

    def answer(self, r, seen):
        self.asked.append(r["gh_user"])
        if self.now[r["gh_user"]] is None:
            raise OSError("suspended")
        return {"running": 0, **json.loads(json.dumps(self.now[r["gh_user"]]))}

    def pick(self, shards=1, repo="Org/web-app"):
        return client.pick_runner(repo, shards)["name"]

    def test_a_small_account_gets_its_share(self):
        self.write(pool=["one", "two"], jobs_two=5)
        self.assertEqual([self.pick() for _ in range(8)].count("two"), 2)       # 16 against 5
        self.now["one"]["jobs"], self.now["two"]["jobs"] = 60, 6
        os.unlink(client.ROOM_FILE)
        self.assertEqual(self.pick(), "two")

    def test_the_limit_follows_what_github_really_runs(self):
        self.write(pool=["one", "two"], jobs_two=5)
        self.now["two"].update(jobs=12, running=9)
        client.accounts(json.load(open(self.config)))
        self.now["two"].update(jobs=0, running=0)
        with mock.patch.object(client, "ROOM_FRESH", 0):
            states, _ = client.accounts(json.load(open(self.config)))
        self.assertEqual((states["one"]["limit"], states["two"]["limit"]), (16, 9))

    def test_the_freest_account_gets_the_run(self):
        self.now["two"]["jobs"] = 10
        self.assertEqual(self.pick(), "one")

    def test_when_both_are_full_the_shorter_queue(self):
        self.now["one"]["jobs"], self.now["two"]["jobs"] = 60, 25
        self.assertEqual(self.pick(), "two")

    def test_runs_that_start_together_spread_out_without_asking_again(self):
        self.assertEqual([self.pick(8) for _ in range(4)], ["two", "one", "two", "one"])
        self.assertEqual(sorted(self.asked), ["one", "two"])

    def test_only_an_account_that_can_read_the_source(self):
        self.now["two"]["sources"] = []
        self.assertEqual(self.pick(), "one")
        self.assertEqual(self.pick(repo="Org/public"), "two")       # no harness has a key: public

    def test_a_silent_account_gets_nothing(self):
        self.now["one"]["jobs"], self.now["two"] = 99, None
        self.assertEqual(self.pick(), "one")
        self.assertEqual(self.pick(repo="Org/unknown"), "one")

    def test_nothing_answers_or_no_pool_is_the_default(self):
        self.now = {"one": None, "two": None}
        self.assertEqual(self.pick(), "one")
        self.write()
        self.asked.clear()
        self.assertEqual((self.pick(), self.asked), ("one", []))

    def test_a_branch_of_the_harness_is_tried_on_the_default(self):
        with mock.patch.dict(os.environ, CLOUD_RUN_HARNESS_REF="x"):
            self.assertEqual(self.pick(), "one")

    def test_an_unchanged_answer_is_not_asked_for_again(self):
        import urllib.error
        answers = {"users/one/repos?per_page=100": [{"full_name": "one/runner"}, {"full_name": "one/app"}],
                   "repos/one/runner/actions/secrets?per_page=100": {"secrets": [{"name": WEB}, {"name": "OTHER"}]},
                   "repos/one/runner/actions/runs?status=in_progress&per_page=100": {"workflow_runs": [{"id": 7}]},
                   "repos/one/runner/actions/runs?status=queued&per_page=100": {"workflow_runs": [{"id": 7}, {"id": 8}]},
                   "repos/one/app/actions/runs?status=in_progress&per_page=100": {"workflow_runs": []},
                   "repos/one/app/actions/runs?status=queued&per_page=100": {"workflow_runs": []},
                   "repos/one/runner/actions/runs/8/jobs?per_page=100": {"jobs": [{"status": "queued"}]},
                   "repos/one/runner/actions/runs/7/jobs?per_page=100": {"jobs": [{"status": "queued"}, {"status": "in_progress"}, {"status": "completed"}]}}
        full = []

        def urlopen(request, timeout):
            path = request.full_url.removeprefix("https://api.github.com/")
            if request.get_header("If-none-match") == "tag":
                raise urllib.error.HTTPError(request.full_url, 304, "", {}, io.BytesIO())
            full.append(path)
            body = io.BytesIO(json.dumps(answers[path]).encode())
            body.headers = {"ETag": "tag"}
            return body
        seen, r = {}, {"harness": "one/runner", "gh_user": "one"}
        with mock.patch("urllib.request.urlopen", urlopen), mock.patch.object(client, "token", return_value="t"):
            for _ in range(3):
                seen = json.loads(json.dumps(seen))
                self.assertEqual(REAL_ACCOUNT_NOW(r, seen), {"jobs": 3, "running": 1, "sources": [WEB]})
        self.assertEqual(sorted(full), sorted(answers))

    def test_room(self):
        self.now["one"]["jobs"], self.now["two"] = 30, {"jobs": 5, "sources": []}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            client.cmd_room(mock.Mock(json=True))
        got = json.loads(out.getvalue())
        self.assertEqual([(got[n]["limit"], got[n]["jobs"], got[n]["room"]) for n in ("one", "two")], [(16, 30, 0), (20, 5, 15)])

    def test_a_run_is_ended_on_the_account_that_has_it(self):
        with mock.patch.object(client, "gh", return_value=subprocess.CompletedProcess([], 0, "", "")) as gh, contextlib.redirect_stdout(io.StringIO()):
            client.cmd_cancel(mock.Mock(run_id=["https://github.com/two/runner/actions/runs/42"]))
        gh.assert_called_once_with(["run", "cancel", "42", "-R", "two/runner"], "two", check=False)

    def test_a_snapshot_is_written_by_a_login_that_can(self):
        for push, expected in (("true", "one"), ("false", "other")):
            with mock.patch.object(client, "gh", return_value=subprocess.CompletedProcess([], 0, push + "\n", "")), \
                    mock.patch.object(client, "user_with", return_value="other"):
                self.assertEqual(client.source_user("Org/web-app", "one"), expected)


if __name__ == "__main__":
    unittest.main()
