#!/usr/bin/env bash
# Install the cloud-run client on this machine and register one harness.
#   client/install.sh NAME OWNER/HARNESS GH_USER [--default]
# Creates ~/.config/cloud-runner/NAME.agekey if missing (the key the harness encrypts results
# for) and prints its public half, which goes in the harness variables RESULT_RECIPIENT and
# SILENT_LOG_RECIPIENT, and NAME-cache.agekey for the build caches (its private half is the harness
# secret CACHE_AGE_KEY, its public half the variable CACHE_RECIPIENT).
set -euo pipefail
name=${1:?name}; harness=${2:?owner/harness}; user=${3:?gh user}; default=${4:-}
here=$(cd "$(dirname "$0")" && pwd)
install -m 755 "$here/cloud-run" "$here/cloud-runners" /usr/local/bin/
dir="$HOME/.config/cloud-runner"; mkdir -p "$dir"; chmod 700 "$dir"
key="$dir/$name.agekey"
[ -f "$key" ] || age-keygen -o "$key" 2>/dev/null
chmod 600 "$key"
python3 - "$dir/runners.json" "$name" "$harness" "$user" "$key" "$default" <<'PY'
import json, os, sys
path, name, harness, user, key, default = sys.argv[1:]
cfg = json.load(open(path)) if os.path.exists(path) else {"default": name, "runners": {}}
cfg["runners"][name] = {**cfg["runners"].get(name, {}), "harness": harness, "gh_user": user, "key": key}
if default == "--default" or len(cfg["runners"]) == 1:
    cfg["default"] = name
json.dump(cfg, open(path, "w"), indent=1)
PY
ckey="$dir/$name-cache.agekey"
[ -f "$ckey" ] || age-keygen -o "$ckey" 2>/dev/null
chmod 600 "$ckey"
echo "recipient: $(age-keygen -y "$key")"
echo "cache recipient: $(age-keygen -y "$ckey")"
