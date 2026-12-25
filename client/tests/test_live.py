"""Live shell keys: made for one run, limited to its ports, forgotten after it, and never in the way of the run."""
import argparse
import contextlib
import importlib.util
import io
import json
import os
import socket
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
        self.people = os.path.join(tmp.name, "ssh_keys")
        for p in (mock.patch.object(client, "LIVE_PEOPLE", self.people), mock.patch.object(client, "LIVE_DIR", self.dir), mock.patch.object(client, "live_keys_file", lambda cfg: self.keys)):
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

    def test_people_enter_with_their_own_keys_without_options(self):
        with open(self.people, "w") as f:
            f.write('ssh-ed25519 AAAAmac mac\n\ncommand="x" ssh-ed25519 AAAAbad bad\n# note\nssh-ed25519 AAAAinf inf more\n')
        got = client.live_grant(self.r["live"], "r-1", "o/r", "cmd", [1], 15)["login_pub"].splitlines()
        self.assertEqual((len(got), got[1:]), (3, ["ssh-ed25519 AAAAmac mac", "ssh-ed25519 AAAAinf inf"]))

    def test_another_machine_asks_the_server(self):
        rid, server, asked = "20261225-101010-abcdef", self.r, []

        def relay(cfg, args, input=None):
            asked.append(args[0])
            out = io.StringIO()
            with mock.patch.object(client, "live_cfg", lambda: server["live"]), mock.patch("sys.stdin", io.StringIO(input or "")), contextlib.redirect_stdout(out):
                client.cmd_live_grant() if args[0] == "live-grant" else client.cmd_live_close(args[1])
            return argparse.Namespace(stdout=out.getvalue())
        r = dict(self.r, live={"via": "boss"})
        with mock.patch.object(client, "live_relay", relay):
            self.assertTrue(client.live_open(r, rid, self.a, "o/r", [1, 2]).startswith("-----BEGIN AGE"))
            self.assertEqual(len(self.lines()), 1)
            client.live_close(r, rid)
        self.assertEqual((asked, self.lines()), (["live-grant", "live-close"], []))
        with mock.patch.object(client, "live_relay", side_effect=OSError) as down:
            self.assertEqual(client.live_open(r, rid, self.a, "o/r", [1]), "")
            self.assertEqual(down.call_count, 1)

    def test_a_request_from_another_machine_is_checked(self):
        good = {"rid": "20261225-101010-abcdef", "repo": "o/r", "recipe": "cmd", "shards": [1], "timeout": 5}
        for bad in ({"rid": "../x"}, {"rid": good["rid"] + "\nx"}, {"shards": []}, {"shards": ["1"]}, {"shards": [65]}, {"repo": "o"},
                    {"recipe": "a b"}, {"timeout": 9999}, {"timeout": "5"}):
            with mock.patch.object(client, "live_cfg", lambda: self.r["live"]), mock.patch("sys.stdin", io.StringIO(json.dumps({**good, **bad}))), \
                    contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit, msg=bad):
                client.cmd_live_grant()
        self.assertFalse(os.path.exists(self.dir))

    def test_a_job_is_found_by_its_name_and_has_its_own_host_key(self):
        rid = "20261225-101010-abcdef"
        port = client.live_grant(self.r["live"], rid, "o/r", "cmd", [1], 15)["ports"]["1"]
        self.assertEqual(client.live_jobs(), [])
        with socket.create_server(("127.0.0.1", port)):
            self.assertEqual([j["host"] for j in client.live_jobs()], ["gh-abcdef-1"])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                client.cmd_live_hostkey("gh-abcdef-1")
                client.cmd_live_hostkey("191.0.2.7")
        self.assertRegex(out.getvalue(), r"^gh-abcdef-1 ssh-ed25519 \S+\n$")
        for name in ("gh-abcdef-2", "gh-../x-1", "x"):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                client.live_job(name)


if __name__ == "__main__":
    unittest.main()
