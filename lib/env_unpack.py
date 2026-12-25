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

# One variable, as dotenv reads it: a quoted value may span lines and be followed by a comment.
ITEM = re.compile(r"""^[ \t]*(?:export[ \t]+)?([A-Za-z_][A-Za-z0-9_]*)[ \t]*=[ \t]*
                      (?:'([^']*)'|"((?:\\.|[^"\\])*)"|([^\r\n]*?))[ \t]*(?:(?<=[ \t])\#[^\r\n]*)?\r?$""", re.M | re.X | re.S)


def variables(text):
    """[(name, value)] of a dotenv file."""
    out = []
    for m in ITEM.finditer(text):
        name, single, double, bare = m.groups()
        if double is not None:
            double = double.replace("\\n", "\n").replace("\\r", "\r")
        out.append((name, next((v for v in (single, double, bare) if v is not None), "")))
    return out


def secrets_in(text):
    """Values worth masking: dotenv values, and any other long line (keys, JSON fields)."""
    out = set()
    for _, v in variables(text):
        if len(v) >= 4:
            out.add(v)
            out.update(x for x in v.split("\\n") if len(x) >= 8)  # escaped multi-line values
    for raw in ITEM.sub("", text).splitlines():
        if len(raw.strip()) >= 12:
            out.add(raw.strip())
    for m in re.finditer(r'"([^"\\]{8,})"', text):  # JSON string values (service account keys)
        out.add(m.group(1))
    return out


def mask(values):
    for v in sorted(values, key=len, reverse=True):
        for part in v.splitlines():
            if part.strip():
                print("::add-mask::" + part.strip().replace("%", "%25"), flush=True)   # the runner decodes %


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
        lines += [f"{k}={shlex.quote(v)}" for k, v in variables(texts[name])]
    with open(vars_sh, "w") as f:
        f.write("\n".join(lines) + ("\n" if lines else ""))
    os.chmod(vars_sh, 0o600)
    print(f"env: {len(manifest['files'])} file(s), {len(lines)} variable(s)")


if __name__ == "__main__":
    main()
