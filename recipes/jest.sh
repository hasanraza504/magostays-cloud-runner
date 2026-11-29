# jest: npm ci, then this shard's part of the jest run (--shard i/N) with ARGS appended.
# The report is $OUT/jest.json; the transform cache is kept in $CACHE/jest.
source "$HARNESS/lib/deps.sh"; deps
export TZ="${TZ:-UTC}"
bash -c "npx jest --ci --silent --json --outputFile '$OUT/jest.json' --shard '$SHARD_INDEX/$SHARD_TOTAL' --cacheDirectory '$CACHE/jest' $ARGS"
