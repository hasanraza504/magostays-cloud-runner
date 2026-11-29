# jest: npm ci, then this shard's part of the jest run (--shard i/N) with ARGS appended.
# Two workers per shard by default (the runner has 4 cores and 16 GB; three jest-expo projects
# per worker ran it out of memory); JEST_WORKERS or a later --maxWorkers in ARGS overrides.
# The report is $OUT/jest.json; the transform cache is kept in $CACHE/jest.
source "$HARNESS/lib/deps.sh"; deps
export TZ="${TZ:-UTC}"
# Jest workers get a 5 GB heap (two fit in the runner's 16 GB): the default ran a large generated
# suite out of memory on the ios and android projects. JEST_HEAP_MB overrides.
export NODE_OPTIONS="${NODE_OPTIONS:-} --max-old-space-size=${JEST_HEAP_MB:-5120}"
workers="--maxWorkers=${JEST_WORKERS:-2}"
case " $ARGS " in *" --runInBand "*|*" -i "*|*"--maxWorkers"*|*" -w "*) workers="";; esac
bash -c "npx jest --ci --silent --json --outputFile '$OUT/jest.json' --shard '$SHARD_INDEX/$SHARD_TOTAL' --cacheDirectory '$CACHE/jest' $workers $ARGS"
