# Cloud runner (magostays)

Runs a recipe (type check, lint, a test suite split over shards, a build, any command) against a
source repository on GitHub's hosted runners. The public log shows each step's script and exit
code only; step output and results are encrypted with age for the owner's machine and uploaded
as short-lived artifacts. No server credentials are stored here: a private source is read with a
repository-scoped read-only deploy key, and env travels encrypted with each run (below). Manual dispatch only; fork pull-request workflows need
approval.

Use it through the client on the owner's machine:

    cloud-run run OWNER/REPO jest --dir ~/repo --shards 16
    cloud-run run OWNER/REPO tsc --ref <sha> -- -p apps/api
    cloud-run run OWNER/REPO cmd -- 'npm ci && npm run build && cp -r dist "$OUT"'
    cloud-run add-source OWNER/REPO          # once per private repository
    cloud-run logs RUN_ID

## More than one account

GitHub limits the jobs one account runs at once, so the same harness can live on several accounts. `runners.json` names
them, and `"pool": ["first", "second"]` shares the work: a run without `--runner` goes to the account with the least work
for its limit whose harness has the source's key. An account that does not answer gets nothing, and `default` runs what is left.

- `"jobs"` is how many jobs an account runs at once (20) and `"keep"` what stays free on it for other work (0). GitHub gives
  a new account fewer than 20: put in what it really runs. When more are seen to run, the client counts with that.
- `cloud-run room` shows the free jobs. `cloud-run cancel` and `cloud-run logs` find the account of a run by themselves.
- `cloud-run add-source OWNER/REPO` gives every harness of the pool a deploy key of its own.
- Snapshots of local changes are pushed with the login of the `default` runner, or another one that may write to the source.
- Each harness has its own caches, so the first run of a repository on a new account is a slow one.

`cloud-runners` manages the accounts from one machine (`"hosts": [SSH_HOST, ...]` in its `runners.json`, and `"source"`, its
checkout of this repository). A machine it cannot reach has `"manager": SSH_HOST` instead: commands given there go to the
manager, and the list is fetched every 10 minutes when something runs.

| Command | What it does |
|---|---|
| `cloud-runners list` / `check` | who is busy; what is missing, out of date or open to others |
| `cloud-runners add LOGIN [--token-stdin]` | repository, keys, secrets, sources, then a test run; work only after that passed. Again: repair |
| `cloud-runners pause` / `resume NAME` | stop and start giving it work |
| `cloud-runners remove NAME [--dry-run]` | stop its work, then delete its deploy keys, secrets and local keys |
| `cloud-runners keys [add NAME < PUB]` | the public keys that may enter running jobs |
| `cloud-runners sync` / `publish` | the list and client to every machine; this repository to every account |
| `cloud-runners check --fix` | repair what needs no person: old harness, missing secrets, keys or sources, machines, file rights |
| `cloud-runners usage [--hours N]` | the most jobs at once and the waits, per account |
| `cloud-runners test NAME` | how many jobs it really runs at once; raises its limit |
| `cloud-runners release` | after a push to main: pull, test, install, publish, sync, check |

An account needs a login (`gh auth login`) on each machine that uses it. A machine without one leaves the account out.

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
`node` (a version, `auto` or `none`), `cache` (`on`/`off`), `timeout` (minutes per shard), `correlation` (the run name).
Variables: `RESULT_RECIPIENT`, `SILENT_LOG_RECIPIENT`, `CACHE_RECIPIENT` (age public keys). Secrets:
`SRC_KEY_<OWNER>_<REPO>` (read-only deploy keys, set by `cloud-run add-source`) and
`CACHE_AGE_KEY` (decrypts the build caches) and `ENV_AGE_KEY` (decrypts a run's env; its
public half is the variable `ENV_RECIPIENT`).

## Env and credentials

A run can carry env files and credentials:

    cloud-run run . jest --env-file apps/if-api/.env --env-vars ~/secrets/test.env
    cloud-run run . cmd --env-file ~/keys/google-play-key.json:google-play-key.json -- '...'

- `--env-file LOCAL[:DEST]` copies a file into the checkout at DEST. The default DEST is the
  file's path in the checkout, or else its name.
- `--env-vars FILE` exports a dotenv file's variables to the recipe.
- **How it is protected:**
  - The client packs the files and age-encrypts them to the `ENV_RECIPIENT` variable. They
    travel with the dispatch as the `env` input, and nothing is stored here.
  - The workflow decrypts them with the `ENV_AGE_KEY` secret. It masks every value in the public
    log before anything runs, and removes the files before the result is packed.
  - The ciphertext is visible in the run's inputs. It cannot be read without the secret.

## Following runs

A run is named by the 6 letters at the end of its id, its number or its link, and its account is found by itself.

- `cloud-run runs [WORD] [--recent N]`: what runs and waits on every account.
- `cloud-run show RUN`: its jobs, and how long each waited and ran. `cloud-run logs RUN --tail 40`: why it failed.
- `cloud-run wait RUN ...`: until they end; exit 0 when all passed. `cloud-run cancel RUN ...` ends them.

## A shell into a running job

When the client's `runners.json` has a `live` entry (`server`, `user`, `server_key`), each job starts an SSH server on its own
localhost and opens a tunnel to that server (`lib/live_shell.py`). The keys are made for the one run and travel in the
`live` input, encrypted like `env`. The tunnel key can only listen on the run's own ports on the server's localhost, and is
removed when the run ends. The step cannot fail the job. `CLOUD_RUN_LIVE=0` leaves it out.

Another machine has `"live": {"via": SSH_HOST, "key": PRIVATE_KEY}` and asks that server for the keys of its runs over ssh. Every
machine and person whose public key is in `cloud-runners keys` can enter any of the jobs:

- `cloud-run ps`, then `cloud-run ssh ID[/SHARD] [-- COMMAND]`: in the checkout, with the recipe's environment.
- `cloud-run ssh-config [--via SSH_HOST] >> ~/.ssh/config`, then `ssh gh-ID-SHARD`, `scp`, `rsync` or an editor.

The job's host key is made for the run and checked, so nothing is trusted on first use.

## Caches

- `node_modules` is kept in the Actions cache, keyed by the lockfile. It holds public packages
  only, and recipes skip `npm ci` on a hit.
- Each shard's build cache (`$CACHE`, which is also `$JARVIS_CI_CACHE`: jest transforms,
  tsbuildinfo, eslint) is age-encrypted to `CACHE_RECIPIENT`. It is uploaded as an asset of the
  `cache` release, but only when it changed, and the next run restores it with the
  `CACHE_AGE_KEY` secret.
- GitHub hosts the build caches. Set `CLOUD_RUN_MIRROR_CACHE=1` to sync a local mirror around
  a run. The `cloud-run cache pull` and `cloud-run cache push` commands also work explicitly.

## Selective results

Checks (jest, vitest, tsc, suite) return their reports only. For a build, use repeated
`--artifact backend-deps.tgz` options to return just the required OUT paths. Reports always
come back. `--reports-only` also works with cmd/npm. Those two recipes retain their full-output
default for compatibility when no selection is given. Output paths are selected on the runner
before encryption, so omitted payloads are neither uploaded nor downloaded.

Successful jobs fetch only their expected result shards. Private logs are fetched for failed
shards, or explicitly with `--logs` / `cloud-run logs RUN_ID`. When enabled, cache mirroring
fetches only the exact shard names used by the current run. Failed downloads are checked and retried; disk
space errors stop with a clear message, and partially authenticated results are never published.
