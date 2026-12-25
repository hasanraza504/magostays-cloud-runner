import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from importlib.machinery import SourceFileLoader

HERE = os.path.dirname(os.path.abspath(__file__))
loader = SourceFileLoader("cloud_run", os.path.join(HERE, "..", "cloud-run"))
spec = importlib.util.spec_from_loader(loader.name, loader)
client = importlib.util.module_from_spec(spec)
loader.exec_module(client)
UNPACK = os.path.join(HERE, "..", "..", "lib", "env_unpack.py")


class EnvBundleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.key = os.path.join(self.tmp, "env.agekey")
        subprocess.run(["age-keygen", "-o", self.key], check=True, capture_output=True)
        self.recipient = subprocess.run(["age-keygen", "-y", self.key], capture_output=True, text=True,
                                        check=True).stdout.strip()
        self.checkout = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(self.checkout, "apps", "if-api"))
        self.dotenv = os.path.join(self.checkout, "apps", "if-api", ".env")
        with open(self.dotenv, "w") as f:
            f.write("# comment\nDATABASE_URL=postgres://u:hunter2secret@db:5432/app\nexport RZP_KEY='rzp_test_abc123'\n"
                    "EMPTY=\nPRIVATE_KEY=\"-----BEGIN KEY-----\\nAAAAbbbbCCCCdddd\\n-----END KEY-----\"\n")
        self.json = os.path.join(self.tmp, "google-play-key.json")
        with open(self.json, "w") as f:
            json.dump({"type": "service_account", "private_key_id": "0123456789abcdef"}, f)

    def roundtrip(self, files, var_files):
        armor = client.env_bundle({"env_recipient": self.recipient}, files, var_files, self.checkout)
        self.assertTrue(armor.startswith("-----BEGIN AGE ENCRYPTED FILE-----"))
        self.assertNotIn("hunter2secret", armor)
        b = os.path.join(self.tmp, "b"); os.makedirs(b, exist_ok=True)
        dec = subprocess.run(["age", "-d", "-i", self.key], input=armor.encode(), capture_output=True, check=True).stdout
        subprocess.run(["tar", "-xzf", "-", "-C", b], input=dec, check=True)
        src = os.path.join(self.tmp, "src"); os.makedirs(src, exist_ok=True)
        vars_sh = os.path.join(self.tmp, "vars.sh")
        out = subprocess.run([sys.executable, UNPACK, b, src, vars_sh], capture_output=True, text=True, check=True).stdout
        return src, vars_sh, out

    def test_files_go_into_the_checkout_and_values_are_masked(self):
        src, vars_sh, out = self.roundtrip([self.dotenv, self.json + ":keys/play.json"], [self.dotenv])
        self.assertTrue(os.path.isfile(os.path.join(src, "apps", "if-api", ".env")))   # its path in the checkout
        self.assertTrue(os.path.isfile(os.path.join(src, "keys", "play.json")))
        masks = {l[len("::add-mask::"):] for l in out.splitlines() if l.startswith("::add-mask::")}
        for v in ("postgres://u:hunter2secret@db:5432/app", "rzp_test_abc123", "0123456789abcdef", "AAAAbbbbCCCCdddd"):
            self.assertIn(v, masks)
        self.assertNotIn("", masks)
        env = subprocess.run(["bash", "-c", f"set -a; . {vars_sh}; set +a; printf '%s|%s|%s' \"$DATABASE_URL\" \"$RZP_KEY\" \"$EMPTY\""],
                             capture_output=True, text=True, check=True).stdout
        self.assertEqual(env, "postgres://u:hunter2secret@db:5432/app|rzp_test_abc123|")
        self.assertIn("env: 2 file(s), 4 variable(s)", out)

    def test_variables_are_read_as_dotenv_reads_them(self):
        f = os.path.join(self.tmp, "more.env")
        with open(f, "w") as out:
            out.write('A="x y" # note\nK="-----BEGIN KEY-----\nabcdefghijklmnop\n-----END KEY-----"\nE="one\\ntwo"\nC=plain#1 # note\nP=50%25offers\r\n'
                      "S='it # s' # x\nJ={\"a\":\"b\"}\nEMPTY=\nN= # only a comment\nQ=\"open\nexport LAST=z\n")
        _, vars_sh, log = self.roundtrip([], [f])
        got = subprocess.run(["bash", "-c", f"set -a; . {vars_sh}; exec {sys.executable} -c 'import os,json; print(json.dumps(dict(os.environ)))'"],
                             capture_output=True, text=True, check=True).stdout
        got = json.loads(got)
        self.assertEqual({k: got.get(k) for k in "AKECPSJNQ"} | {"EMPTY": got.get("EMPTY"), "LAST": got.get("LAST")}, {
            "A": "x y", "K": "-----BEGIN KEY-----\nabcdefghijklmnop\n-----END KEY-----", "E": "one\ntwo", "C": "plain#1", "P": "50%25offers",
            "S": "it # s", "J": '{"a":"b"}', "N": "", "Q": '"open', "EMPTY": "", "LAST": "z"})
        self.assertIn("::add-mask::50%2525offers", log)
        self.assertIn("::add-mask::abcdefghijklmnop", log)

    def test_destination_must_stay_inside_the_checkout(self):
        with self.assertRaises(SystemExit):
            client.env_bundle({"env_recipient": self.recipient}, [self.dotenv + ":../escape"], [], self.checkout)

    def test_no_env_key_is_a_clear_error(self):
        with self.assertRaises(SystemExit):
            client.env_bundle({}, [self.dotenv], [], self.checkout)

    def test_nothing_asked_means_no_bundle(self):
        self.assertEqual(client.env_bundle({}, [], [], self.checkout), "")


if __name__ == "__main__":
    unittest.main()
