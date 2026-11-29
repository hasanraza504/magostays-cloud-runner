# vitest: npm ci at the root, then this shard's part of `vitest run` with ARGS (for example
# "--root packages/services"). The report is $OUT/vitest.json (jest-compatible JSON).
source "$HARNESS/lib/deps.sh"; deps
bash -c "npx vitest run --shard '$SHARD_INDEX/$SHARD_TOTAL' --reporter=json --outputFile '$OUT/vitest.json' $ARGS"
