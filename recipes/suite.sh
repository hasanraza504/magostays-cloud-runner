# suite: run one jarvis-ci suite (ARGS = its name) from the source's own suite file
# (ci/suites.json or tools/ci/monorepo-suites.json), as jarvis-ci would but without Docker.
file=""
for f in ci/suites.json tools/ci/monorepo-suites.json; do [ -f "$f" ] && file=$f && break; done
[ -n "$file" ] || { echo "no suite file in the source"; exit 2; }
cmd=$(python3 - "$file" "$ARGS" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
suites = data["suites"] if isinstance(data, dict) else data
match = [s for s in suites if s["name"] == sys.argv[2].strip()]
if not match:
    sys.exit("no suite named %r; suites: %s" % (sys.argv[2], ", ".join(s["name"] for s in suites)))
print(match[0]["cmd"])
PY
)
export JARVIS_CI_CACHE="$RUNNER_TEMP/suite-cache"
mkdir -p "$JARVIS_CI_CACHE"
bash -eo pipefail -c "$cmd" 2>&1 | tee "$OUT/output.txt"
