import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HARNESS = Path(__file__).resolve().parents[2]


class DepsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = Path(tmp.name)
        self.src = self.top / "src"
        for folder in (".", "tools/api-gen", "tools/plain"):
            (self.src / folder).mkdir(parents=True, exist_ok=True)
        self.lock(".", {"": {}, "node_modules/a": {}})
        self.lock("tools/api-gen", {"": {}, "node_modules/b": {}})
        # npm stand-in: notes the folder and leaves the marker a finished npm ci leaves.
        npm = self.top / "bin" / "npm"
        npm.parent.mkdir()
        npm.write_text('#!/bin/bash\npwd >> "$OUT/calls"\nmkdir -p node_modules; echo {} > node_modules/.package-lock.json\n')
        npm.chmod(0o755)
        (self.top / "out").mkdir()

    def lock(self, folder, packages):
        (self.src / folder / "package-lock.json").write_text(json.dumps({"packages": packages}))

    def install(self, folder):
        (self.src / folder / "node_modules").mkdir()
        (self.src / folder / "node_modules" / ".package-lock.json").write_text("{}")

    def missing(self):
        return subprocess.run(["python3", str(HARNESS / "lib/deps_missing.py"), str(self.src)],
                              capture_output=True, text=True, check=True).stdout.split()

    def deps(self, hit):
        calls = self.top / "out" / "calls"
        calls.unlink(missing_ok=True)
        env = {**os.environ, "PATH": f"{self.top / 'bin'}:{os.environ['PATH']}", "HARNESS": str(HARNESS),
               "OUT": str(self.top / "out"), "NM_HIT": "true" if hit else ""}
        subprocess.run(["bash", "-eo", "pipefail", "-c", 'source "$HARNESS/lib/deps.sh"; deps'],
                       cwd=self.src, env=env, check=True, capture_output=True)
        lines = calls.read_text().split() if calls.exists() else []
        return [Path(line).relative_to(self.src.resolve()).as_posix() for line in lines]

    def test_cache_without_a_tools_package_gets_only_that_package(self):
        self.install(".")
        self.assertEqual(self.missing(), ["tools/api-gen"])
        self.assertEqual(self.deps(hit=True), ["tools/api-gen"])
        self.assertEqual(self.missing(), [])

    def test_complete_cache_installs_nothing(self):
        self.install(".")
        self.install("tools/api-gen")
        self.assertEqual(self.deps(hit=True), [])

    def test_no_cache_installs_everything(self):
        self.assertEqual(self.deps(hit=False), [".", "tools/api-gen"])

    def test_a_lockfile_without_packages_is_never_missing(self):
        self.lock("tools/plain", {"": {}})
        self.install(".")
        self.install("tools/api-gen")
        self.assertEqual(self.missing(), [])


if __name__ == "__main__":
    unittest.main()
