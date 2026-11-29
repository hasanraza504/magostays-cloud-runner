# tsc: npm ci, then tsc --noEmit with ARGS (for example "-p apps/if-api"). Errors in $OUT/tsc.txt.
source "$HARNESS/lib/deps.sh"; deps
set +e
bash -c "npx tsc --noEmit --pretty false --incremental --tsBuildInfoFile '$CACHE/tsc.tsbuildinfo' $ARGS" >"$OUT/tsc.txt" 2>&1
code=$?
echo "$(grep -c 'error TS' "$OUT/tsc.txt") type errors"
exit $code
