# vitest: npm ci at the root, then this shard's part of `vitest run` with ARGS (for example
# "--root packages/services"). The report is $OUT/vitest.json (jest-compatible JSON).
# With more shards than test files vitest refuses to run any, so an empty shard is allowed; the client fails a run
# in which no shard had a test.
source "$HARNESS/lib/deps.sh"; deps
empty=""; [ "$SHARD_TOTAL" -gt 1 ] && empty="--passWithNoTests"
bash -c "npx vitest run --shard '$SHARD_INDEX/$SHARD_TOTAL' $empty --reporter=json --outputFile '$OUT/vitest.json' $ARGS"
