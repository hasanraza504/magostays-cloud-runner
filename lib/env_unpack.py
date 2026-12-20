"""Place a decrypted env bundle: mask every value in the public log, copy the files into the
checkout, and write the dotenv variables as a shell file the recipe step sources.

  env_unpack.py BUNDLE_DIR CHECKOUT VARS_SH

The bundle holds manifest.json ({"files": {dest: name}, "vars": [name]}) and f/<name>.
"""
import json
import os
import re
import shlex
import shutil
import sys

LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")


def unquote(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    return re.sub(r"\s+#.*$", "", v)


def secrets_in(text):
    """Values worth masking: dotenv values, and any other long line (keys, JSON fields)."""
    out = set()
    for raw in text.splitlines():
        m = LINE.match(raw)
        if m:
            v = unquote(m.group(2))
            if len(v) >= 4:
                out.add(v)
                out.update(x for x in v.split("\\n") if len(x) >= 8)  # escaped multi-line values
        elif len(raw.strip()) >= 12:
            out.add(raw.strip())
    for m in re.finditer(r'"([^"\\]{8,})"', text):  # JSON string values (service account keys)
        out.add(m.group(1))
    return out


def mask(values):
    for v in sorted(values, key=len, reverse=True):
        for part in v.splitlines():
            if part.strip():
                print("::add-mask::" + part.strip(), flush=True)


def main():
    bundle, checkout, vars_sh = sys.argv[1:4]
    manifest = json.load(open(os.path.join(bundle, "manifest.json")))
    root = os.path.realpath(checkout)
    texts = {name: open(os.path.join(bundle, "f", name), errors="replace").read()
             for name in list(manifest["files"].values()) + manifest["vars"]}
    mask(set().union(*(secrets_in(t) for t in texts.values())) if texts else set())
    for dest, name in manifest["files"].items():
        target = os.path.realpath(os.path.join(root, dest))
        if os.path.commonpath([target, root]) != root:
            sys.exit(f"env file outside the checkout: {dest}")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(os.path.join(bundle, "f", name), target)
        os.chmod(target, 0o600)
    lines = []
    for name in manifest["vars"]:
        for raw in texts[name].splitlines():
            m = LINE.match(raw)
            if m:
                lines.append(f"{m.group(1)}={shlex.quote(unquote(m.group(2)))}")
    with open(vars_sh, "w") as f:
        f.write("\n".join(lines) + ("\n" if lines else ""))
    os.chmod(vars_sh, 0o600)
    print(f"env: {len(manifest['files'])} file(s), {len(lines)} variable(s)")


if __name__ == "__main__":
    main()
