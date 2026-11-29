# deps: install the source's npm dependencies (the root and every tools/*/ package with its own
# lockfile), unless node_modules came from the cache for these exact lockfiles. Sourced by recipes.
deps() {
  [ -f package-lock.json ] || return 0
  if [ "${NM_HIT:-}" = true ] && [ -d node_modules ]; then
    echo "node_modules from the cache"
    return 0
  fi
  local d
  for d in . tools/*/; do
    [ -f "$d/package-lock.json" ] || continue
    (cd "$d" && npm ci --no-audit --no-fund >>"$OUT/npm-ci.log" 2>&1) || { echo "npm ci failed in $d"; tail -40 "$OUT/npm-ci.log"; return 1; }
  done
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
