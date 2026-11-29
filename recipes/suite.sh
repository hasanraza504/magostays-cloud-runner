# suite: run one jarvis-ci suite (ARGS = its name) from the source's own suite file
# (ci/suites.json or tools/ci/monorepo-suites.json), as jarvis-ci would but without Docker.
file=""
for f in ci/suites.json tools/ci/monorepo-suites.json; do [ -f "$f" ] && file=$f && break; done
[ -n "$file" ] || { echo "no suite file in the source"; exit 2; }
# Prints the suite's command, then "browsers" when an npm script it runs calls Playwright.
out=$(python3 - "$file" "$ARGS" <<'PY'
import json, re, sys
data = json.load(open(sys.argv[1]))
suites = data["suites"] if isinstance(data, dict) else data
match = [s for s in suites if s["name"] == sys.argv[2].strip()]
if not match:
    sys.exit("no suite named %r; suites: %s" % (sys.argv[2], ", ".join(s["name"] for s in suites)))
cmd = match[0]["cmd"]
try:
    scripts = json.load(open("package.json")).get("scripts", {})
except (OSError, ValueError):
    scripts = {}
seen, todo, browsers = set(), re.findall(r"npm run(?: -s)? ([\w:.-]+)", cmd), "playwright" in cmd
while todo:
    name = todo.pop()
    if name in seen or name not in scripts:
        continue
    seen.add(name)
    browsers = browsers or "playwright" in scripts[name] or "lhci" in scripts[name]
    todo += re.findall(r"npm run(?: -s)? ([\w:.-]+)", scripts[name])
print(cmd)
print("browsers" if browsers else "")
print(match[0].get("image", ""))
PY
) || exit 2
cmd=$(printf '%s\n' "$out" | sed -n 1p)
want=$(printf '%s\n' "$out" | sed -n 2p)
image=$(printf '%s\n' "$out" | sed -n 3p)
# Install once, through the node_modules cache (deps); the suite's own `npm ci` would delete what
# the cache restored and download it again, so it is skipped. The lockfiles are the same either way.
source "$HARNESS/lib/deps.sh"; deps
cmd=$(printf '%s' "$cmd" | sed -E 's/npm ci( --prefix [^ &;]+)? *&& *//g')
# JARVIS_CI_CACHE is the shard's build cache, kept between runs.
if [ "$want" = browsers ] && [[ "$image" == jarvis-ci/playwright:* ]] && [ -f ci/playwright.Dockerfile ] && command -v docker >/dev/null; then
  # jarvis-ci runs Playwright suites in its own image (ci/playwright.Dockerfile: Playwright's
  # image with the app's Node). Screenshot baselines are recorded there, so the suite runs in the
  # same image here, built from the source's Dockerfile; node_modules and the cache are mounted.
  docker build -q -t "$image" -f ci/playwright.Dockerfile ci >"$OUT/image.log" 2>&1 \
    || { echo "could not build $image"; tail -30 "$OUT/image.log"; exit 1; }
  echo "running in $image"
  # $OUT is mounted too, so a suite can hand files back (for example re-recorded screenshots).
  docker run --rm --ipc=host --init -v "$PWD:/src" -v "$JARVIS_CI_CACHE:/cache" -v "$OUT:/out" -w /src \
    -e CI=true -e JARVIS_CI_CACHE=/cache -e OUT=/out -e TZ="${TZ:-UTC}" "$image" \
    bash -eo pipefail -c "$cmd" 2>&1 | tee "$OUT/output.txt"
else
  if [ "$want" = browsers ]; then browsers; fi
  bash -eo pipefail -c "$cmd" 2>&1 | tee "$OUT/output.txt"
fi
