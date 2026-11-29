# npm: npm ci, then `npm run ARGS` (for example "typecheck" or "lint -- --max-warnings 0").
source "$HARNESS/lib/deps.sh"; deps
bash -eo pipefail -c "npm run $ARGS" 2>&1 | tee "$OUT/output.txt"
