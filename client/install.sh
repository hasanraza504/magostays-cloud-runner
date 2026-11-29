#!/usr/bin/env bash
# Install the cloud-run client on this machine and register one harness.
#   client/install.sh NAME OWNER/HARNESS GH_USER [--default]
# Creates ~/.config/cloud-runner/NAME.agekey if missing (the key the harness encrypts results
# for) and prints its public half, which goes in the harness variables RESULT_RECIPIENT and
# SILENT_LOG_RECIPIENT.
set -euo pipefail
name=${1:?name}; harness=${2:?owner/harness}; user=${3:?gh user}; default=${4:-}
here=$(cd "$(dirname "$0")" && pwd)
install -m 755 "$here/cloud-run" /usr/local/bin/cloud-run
dir="$HOME/.config/cloud-runner"; mkdir -p "$dir"; chmod 700 "$dir"
key="$dir/$name.agekey"
[ -f "$key" ] || age-keygen -o "$key" 2>/dev/null
chmod 600 "$key"
python3 - "$dir/runners.json" "$name" "$harness" "$user" "$key" "$default" <<'PY'
import json, os, sys
path, name, harness, user, key, default = sys.argv[1:]
cfg = json.load(open(path)) if os.path.exists(path) else {"default": name, "runners": {}}
cfg["runners"][name] = {"harness": harness, "gh_user": user, "key": key}
if default == "--default" or len(cfg["runners"]) == 1:
    cfg["default"] = name
json.dump(cfg, open(path, "w"), indent=1)
PY
echo "recipient: $(age-keygen -y "$key")"
