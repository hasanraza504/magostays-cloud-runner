"""Live shell keys: made for one run, limited to its ports, forgotten after it, and never in the way of the run."""
import argparse
import importlib.util
import json
import os
import subprocess
import tempfile
import time
import unittest
from importlib.machinery import SourceFileLoader
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
loader = SourceFileLoader("cloud_run", os.path.join(HERE, "..", "cloud-run"))
spec = importlib.util.spec_from_loader(loader.name, loader)
client = importlib.util.module_from_spec(spec)
loader.exec_module(client)


class LiveKeysTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir, self.keys = os.path.join(tmp.name, "live"), os.path.join(tmp.name, "authorized_keys")
        key = os.path.join(tmp.name, "env.agekey")
        subprocess.run(["age-keygen", "-o", key], check=True, capture_output=True)
        self.key = key
        to = subprocess.run(["age-keygen", "-y", key], capture_output=True, text=True, check=True).stdout.strip()
        self.r = {"env_recipient": to, "live": {"server": "192.0.2.1", "user": "x", "server_key": "ssh-ed25519 AAAA"}}
        self.a = argparse.Namespace(os="ubuntu-latest", timeout=15, recipe="cmd")
        for p in (mock.patch.object(client, "LIVE_DIR", self.dir), mock.patch.object(client, "live_keys_file", lambda cfg: self.keys)):
            p.start()
            self.addCleanup(p.stop)

    def lines(self):
        return open(self.keys).read().splitlines()

    def test_two_runs_have_their_own_keys_and_ports_and_leave_nothing(self):
        one = client.live_open(self.r, "r-1", self.a, "o/r", [1, 2])
        client.live_open(self.r, "r-2", self.a, "o/r", [1])
        self.assertTrue(one.startswith("-----BEGIN AGE ENCRYPTED FILE-----"))
        b = json.loads(subprocess.run(["age", "-d", "-i", self.key], input=one.encode(), capture_output=True, check=True).stdout)
        runs = [json.load(open(os.path.join(self.dir, x, "run.json"))) for x in ("r-1", "r-2")]
        self.assertEqual(b["ports"], runs[0]["ports"])
        self.assertEqual(len({p for x in runs for p in x["ports"].values()}), 3)
        self.assertEqual(len(self.lines()), 2)
        self.assertRegex(self.lines()[0], r'^restrict,port-forwarding,permitopen="127.0.0.1:1",(permitlisten="127.0.0.1:\d+",){2}'
                                          r'expiry-time="\d{12}Z" ssh-ed25519 \S+ r-1$')
        self.assertEqual(sorted(os.listdir(os.path.join(self.dir, "r-1"))),
                         ["host.pub", "known_hosts", "login", "login.pub", "run.json"])
        client.live_close(self.r, "r-1")
        self.assertEqual((len(self.lines()), sorted(os.listdir(self.dir))), (1, ["lock", "r-2"]))

    def test_an_expired_run_is_forgotten_by_the_next(self):
        client.live_open(self.r, "r-1", self.a, "o/r", [1])
        f = os.path.join(self.dir, "r-1", "run.json")
        run = json.load(open(f))
        json.dump(dict(run, expires=time.time() - 1), open(f, "w"))
        client.live_open(self.r, "r-2", self.a, "o/r", [1])
        self.assertEqual([x.split(" ")[-1] for x in self.lines()], ["r-2"])

    def test_without_it_the_run_goes_on(self):
        with mock.patch.dict(os.environ, CLOUD_RUN_LIVE="0"):
            self.assertEqual(client.live_open(self.r, "r-1", self.a, "o/r", [1]), "")
        self.assertEqual(client.live_open({"env_recipient": "x"}, "r-1", self.a, "o/r", [1]), "")
        self.assertEqual(client.live_open(dict(self.r, env_recipient="wrong"), "r-1", self.a, "o/r", [1]), "")
        self.assertFalse(os.path.exists(os.path.join(self.dir, "r-1")))
        self.assertEqual(self.lines(), [])


if __name__ == "__main__":
    unittest.main()
