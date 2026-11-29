# deps: install the source's npm dependencies, unless node_modules came from the cache for this
# exact lockfile. Sourced by the recipes.
deps() {
  [ -f package-lock.json ] || return 0
  if [ "${NM_HIT:-}" = true ] && [ -d node_modules ]; then
    echo "node_modules from the cache"
    return 0
  fi
  npm ci --no-audit --no-fund >"$OUT/npm-ci.log" 2>&1 || { tail -40 "$OUT/npm-ci.log"; return 1; }
}
