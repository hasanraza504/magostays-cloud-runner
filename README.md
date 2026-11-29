# Cloud runner (magostays)

Runs a recipe (type check, lint, a test suite split over shards, a build, any command) against a
source repository on GitHub's hosted runners. The public log shows each step's script and exit
code only; step output and results are encrypted with age for the owner's machine and uploaded
as short-lived artifacts. No server credentials are stored here: a private source is read with a
repository-scoped read-only deploy key. Manual dispatch only; fork pull-request workflows need
approval.

Use it through the client on the owner's machine:

    cloud-run run OWNER/REPO jest --dir ~/repo --shards 16
    cloud-run run OWNER/REPO tsc --ref <sha> -- -p apps/api
    cloud-run run OWNER/REPO cmd -- 'npm ci && npm run build && cp -r dist "$OUT"'
    cloud-run add-source OWNER/REPO          # once per private repository
    cloud-run logs RUN_ID

## Recipes

Each recipe is `recipes/<name>.sh`, run in the source checkout with `SRC`, `OUT` (files written
there come back), `ARGS`, `SHARD_INDEX` and `SHARD_TOTAL` set.

| Recipe | Does |
|---|---|
| `cmd` | runs ARGS as a bash command |
| `npm` | `npm ci`, then `npm run ARGS` |
| `tsc` | `npm ci`, then `tsc --noEmit ARGS`; errors in `tsc.txt` |
| `jest` | `npm ci`, then `jest --shard i/N ARGS`; report `jest.json` |
| `vitest` | `npm ci`, then `vitest run --shard i/N ARGS`; report `vitest.json` |
| `suite` | one jarvis-ci suite (ARGS = name) from the source's suite file |

## Inputs

`repo`, `ref`, `recipe`, `args`, `shards` (a JSON list), `os` (`ubuntu-latest`, `macos-26`, …),
`node` (a version, `auto` or `none`), `timeout` (minutes per shard), `correlation` (the run name).
Variables: `RESULT_RECIPIENT`, `SILENT_LOG_RECIPIENT` (age public keys). Secrets:
`SRC_KEY_<OWNER>_<REPO>` (read-only deploy keys, set by `cloud-run add-source`).
