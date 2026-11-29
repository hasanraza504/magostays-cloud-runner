# npm: npm ci, then `npm run ARGS` (for example "typecheck" or "lint -- --max-warnings 0").
npm ci --no-audit --no-fund >"$OUT/npm-ci.log" 2>&1 || { tail -40 "$OUT/npm-ci.log"; exit 1; }
bash -eo pipefail -c "npm run $ARGS" 2>&1 | tee "$OUT/output.txt"
