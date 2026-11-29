# jest: npm ci, then this shard's part of the jest run (--shard i/N) with ARGS appended.
# The report is $OUT/jest.json.
npm ci --no-audit --no-fund >"$OUT/npm-ci.log" 2>&1 || { tail -40 "$OUT/npm-ci.log"; exit 1; }
export TZ="${TZ:-UTC}"
bash -c "npx jest --ci --silent --json --outputFile '$OUT/jest.json' --shard '$SHARD_INDEX/$SHARD_TOTAL' $ARGS"
