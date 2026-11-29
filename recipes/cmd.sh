# cmd: run ARGS as a bash command in the source checkout. Files written to $OUT come back.
bash -eo pipefail -c "$ARGS"
