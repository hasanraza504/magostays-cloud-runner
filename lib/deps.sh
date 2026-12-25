# deps: install the source's npm dependencies (the root and every tools/*/ package with its own
# lockfile). What the cache restored for these exact lockfiles is kept; a folder it lacks is installed.
# Sourced by recipes.
deps() {
  [ -f package-lock.json ] || return 0
  local d dirs
  if [ "${NM_HIT:-}" = true ] && [ -d node_modules ]; then
    dirs=$(python3 "$HARNESS/lib/deps_missing.py" .) || return 1
    if [ -z "$dirs" ]; then
      echo "node_modules from the cache"
      return 0
    fi
    echo "node_modules from the cache, without: $(echo $dirs)"
  else
    dirs=$(for d in . tools/*/; do [ -f "$d/package-lock.json" ] && echo "$d"; done; true)
  fi
  while IFS= read -r d; do
    (cd "$d" && npm ci --no-audit --no-fund >>"$OUT/npm-ci.log" 2>&1 </dev/null) || { echo "npm ci failed in $d"; tail -40 "$OUT/npm-ci.log"; return 1; }
  done <<<"$dirs"
}

# browsers: the Playwright browsers of the source's own Playwright version, with their system
# libraries. The browsers themselves sit in ~/.cache/ms-playwright, which the workflow restores
# and saves by that version, so a warm run only installs the libraries.
browsers() {
  [ -x node_modules/.bin/playwright ] || { echo "no Playwright in node_modules"; return 0; }
  npx playwright install --with-deps chromium webkit firefox >>"$OUT/browsers.log" 2>&1 \
    || { echo "playwright install failed"; tail -40 "$OUT/browsers.log"; return 1; }
  echo "browsers ready: $(node_modules/.bin/playwright --version)"
}
