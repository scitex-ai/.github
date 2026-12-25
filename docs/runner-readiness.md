# Self-hosted runner readiness

A self-hosted runner must pass `scripts/runner-readiness.sh` **before** it is
given organization labels (`scitex-org-cpu`, `scitex-docker`, `scitex-ci`, …)
or moved into the `Organization` runner group. The check is read-only: it
reports what is missing and fixes nothing.

Run it on the host, as the runner account, against every runner directory on
that host, with the labels the runners will carry:

```bash
bash scripts/runner-readiness.sh \
  --labels self-hosted,Linux,X64,scitex-org-cpu \
  /scratch/<user>/runners/actions-runner-org-02 \
  /scratch/<user>/runners/actions-runner-org-03
```

Output is one `PASS`/`FAIL` line per check, then `READY` or
`NOT READY: N check(s) failed`. The exit status is 0 only when every check
passes. Paste the full output into the provisioning card.

## What it checks and why

| Check | Failure it prevents |
|---|---|
| No dangling `~/.scitex/*` symlinks | 2026-11-28: three compute-01 runners joined the pool with 17 dangling links. An import-time `mkdir` under `~/.scitex/cloud` then failed every hub `cli-import-smoke` job that landed there. |
| `git`, `curl`, `tar`, `bash`, `python3` on PATH | Jobs fail before any project code runs. |
| `scitex-docker` label ⇒ `docker` binary and `docker` group | Container and service jobs fail at "Initialize containers". |
| `scitex-ci`/`scitex-sif` label ⇒ `apptainer` | SIF lanes stop with "no apptainer on this runner". |
| Free space on `/` and `/scratch` ≥ 20 GiB (`READINESS_MIN_FREE_GIB`) | Tool caches and job temp fill the disk in the middle of a run. |
| `.env` sets `RUNNER_TOOL_CACHE` and `AGENT_TOOLSDIRECTORY` | Runners share one mutable tool cache, and `@actions/tool-cache` deletes trees that other jobs are reading (see `pytest-matrix.yml`). |
| `CI_SCRATCH_ROOT`, if set, is an absolute, writable, non-symlink directory | The SIF drivers' shared uv cache falls back to a cold cache for every leg. |
| The runner's `systemd --user` unit starts it with `/usr/bin/env -i …` | Jobs inherit the user manager's whole environment. Leak incident: 2026-11-17. |

## Capability label `docker`

`docker` is a **capability** label, not a pool label. A runner gets it only
when its host has a working docker daemon that the runner account can use: the
`docker` binary, membership in the `docker` group, and `docker info` answering.
This check passes for any runner labelled `docker` (or `scitex-docker`).

Jobs that need a docker daemon on the host require the label through runner
admission's `require_labels` input. `pytest-matrix` does this automatically when
it is called with `postgres: true`, because its postgres service container needs
docker. A docker-less host therefore never receives such a job, whatever pool
labels (`scitex-org-cpu`, …) it carries. Before this change, compute-01's runners
received postgres jobs and failed at "Initialize containers" with
`docker: command not found` (scitex-ai/.github#146).

| Host | docker | `docker` label | `scitex-docker` label |
|---|---|---|---|
| scitex-compute-01 | no | no (in the org pool without docker since 2026-12-03, after a READY readiness run; docker jobs never route there) | no |
| scitex-compute-02 | yes (29.x) | yes | yes |
| scitex-compute-03 | yes (29.1.3, root `/scratch/docker`) | yes | yes |
| scitex-compute-04 | yes (29.1.3, root `/scratch/docker`) | yes on its org runners (982, 1059–1064) | yes on the same runners, since 2026-12-03 |

### `scitex-docker` on compute-04 (2026-12-03)

Leaf repositories with their own docker-service jobs (for example
scitex-clew's postgres-backed `pytest-matrix`, scitex-hub's test lanes and
scitex-sdk's `publish`) request `scitex-docker` directly in `runs-on`, not
`docker`. On 2026-12-03 only nine runners (compute-02 and compute-03) carried
it. All nine were busy, 18 jobs requesting it were queued, and
four compute-04 runners that already had docker sat idle. The compute-04 org
runners (982, 1059–1064) now carry `scitex-docker` as well. The evidence:

- `scripts/runner-readiness.sh --labels self-hosted,Linux,X64,scitex-ci,scitex-org-cpu,scitex-local-cpu,scitex-docker,docker`
  against `/scratch/ywatanabe/ci/actions-runner-org-0{3..8}` and
  `~/actions-runner-org` printed `READY`. Each runner is started by
  `actions-runner-ci04@NN.service` or `actions-runner-org.service` with
  `/usr/bin/env -i`. The `~/actions-runner-org-0{3..8}` directories are stale
  copies that no unit starts, so do not run readiness against them.
- A probe started the digest-pinned `postgres:16` service image with
  `-p 127.0.0.1::5432`. `pg_isready` accepted connections on the published
  loopback port.

The IO release profile still admits compute-03 only. That restriction is
about IO's private PostgreSQL cluster qualification, not docker, and this
label does not change it.

Grant or remove it with the API, which is reversible:

```bash
gh api -X POST   orgs/scitex-ai/actions/runners/<id>/labels -f 'labels[]=docker'
gh api -X DELETE orgs/scitex-ai/actions/runners/<id>/labels/docker
```

## Host-set label `scitex-sif-dev-writer`

Dev (`ci-sif-matrix.yml`) and Writer (`leaf-release-sif.yml`) native jobs run
on a qualified **host set**, compute-01 and compute-04, not on one host. Each
host keeps its own measured Apptainer runtime and receipt:

| Host | Apptainer | Dev receipt | Writer receipt |
|---|---|---|---|
| scitex-compute-01 | 1.5.5 (`5dc04ef6…`) | `dev-apptainer-1.5.5-compute-01-20261203.json` | `writer-apptainer-1.5.5-compute-01-20261203.json` |
| scitex-compute-04 | 1.5.3 (`7bdb501f…`) | `dev-apptainer-1.5.3-compute-04-20261203.json` | `writer-apptainer-1.5.3-compute-04-20261203.json` |

The Writer receipts were measured with the release script `release-identity.py` of
2.59 (`78356b2d…`). The registered value is the one of 2.60 (`0ea7127f…`), which also
checks the workspace template in the wheel; the change was reviewed, not measured
again. The first release of 2.60 runs all three suites and the build with it.
The same holds for `run-in-sif.sh` (`94dece62…` measured, `690d6917…` registered),
`build-in-sif.sh` (`5c094b42…`, `455a0a06…`) and `publish-in-sif.sh` (`d7fd488c…`,
`92ab3621…`): one number changed, the removal of the job's own temporary folder may
take 120 s instead of 10 s.

`runs-on` labels are AND-only, so routing uses one capability label that only
this host set carries: `scitex-sif-dev-writer`, on runners 1124–1126
(compute-01) and 982, 1059–1064 (compute-04). The plan carries `runtimes`
(host → runtime). Before the unchanged file gate, the native job's "Select
this host's qualified runtime" step binds `runtimes[hostname]` and refuses any
other host (`runtime-host-unqualified`). The gate then verifies that exact
binary. compute-04 keeps Apptainer 1.5.3 because SAC, IO, Scholar, Browser
and Stats are registered on that binary.

To add a host: measure both profiles there with the #155 method, commit the
receipts, add the host's runtime to `WRITER_HOST_RUNTIMES` and the dev
profile's `nativeHostRuntimes`, then grant the label:

```bash
gh api -X POST orgs/scitex-ai/actions/runners/<id>/labels -f 'labels[]=scitex-sif-dev-writer'
```

## Jobs never use the runner account's HOME

Org runners run as a real user account, so the runner process's `HOME` is
that account's home. Every native job therefore starts with the
`.github/actions/job-home` step (scripts/job-home.sh), which does three things:

- gives the job its own `HOME`, `XDG_*_HOME` and `SCITEX_DIR` under `runner.temp`;
- points `UV_CACHE_DIR` and `PIP_CACHE_DIR` at the CI-owned cache root
  (`CI_SCRATCH_ROOT`, else `<account home>/.cache/scitex-ci`);
- fails the job if `HOME` still resolves to the account home.

The readiness check covers what that step cannot: state that agents and tools
on the host read directly, and the runner's service configuration.
