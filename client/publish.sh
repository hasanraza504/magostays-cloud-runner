#!/usr/bin/env bash
# Push main to the harness of every account in runners.json, so that they all run the same workflow.
#   client/publish.sh
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
[ "$(git branch --show-current)" = main ] && [ -z "$(git status --porcelain)" ] || { echo "publish.sh: commit on main first" >&2; exit 1; }
python3 -c 'import json, os
for r in json.load(open(os.path.expanduser("~/.config/cloud-runner/runners.json")))["runners"].values(): print(r["harness"], r["gh_user"])' |
while read -r harness user; do
  git -c credential.helper= -c "credential.helper=!f() { echo username=x-access-token; echo \"password=\$(gh auth token --user $user)\"; }; f" \
    push -q "https://github.com/$harness.git" main:main </dev/null
  echo "$harness: $(git rev-parse --short main)"
done
