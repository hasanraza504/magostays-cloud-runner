# tsc: npm ci, then tsc --noEmit with ARGS (for example "-p apps/if-api"). Errors in $OUT/tsc.txt.
npm ci --no-audit --no-fund >"$OUT/npm-ci.log" 2>&1 || { tail -40 "$OUT/npm-ci.log"; exit 1; }
set +e
bash -c "npx tsc --noEmit --pretty false $ARGS" >"$OUT/tsc.txt" 2>&1
code=$?
echo "$(grep -c 'error TS' "$OUT/tsc.txt") type errors"
exit $code
