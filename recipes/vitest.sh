# vitest: npm ci at the root, then this shard's part of `vitest run` with ARGS (for example
# "--root packages/services"). The report is $OUT/vitest.json (jest-compatible JSON).
npm ci --no-audit --no-fund >"$OUT/npm-ci.log" 2>&1 || { tail -40 "$OUT/npm-ci.log"; exit 1; }
bash -c "npx vitest run --shard '$SHARD_INDEX/$SHARD_TOTAL' --reporter=json --outputFile '$OUT/vitest.json' $ARGS"
