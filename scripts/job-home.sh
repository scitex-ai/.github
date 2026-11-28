#!/usr/bin/env bash
# Job-owned HOME for self-hosted runners.
#
# Org runners run as a real user account with HOME set to that account's home.
# Without this, every job step reads and writes the account's live ~/.scitex,
# ~/.config, ~/.cache and ~/.local state, which agents, dotfiles sync and the
# operator share. A dangling ~/.scitex/<pkg> symlink there then fails unrelated
# PR checks, and a job can corrupt state it does not own.
#
#   setup   create a fresh HOME (plus XDG_*_HOME and SCITEX_DIR) under
#           RUNNER_TEMP and export it through GITHUB_ENV. RUNNER_TEMP is
#           emptied by the runner after every job, so nothing outlives the job.
#   verify  fail unless HOME and SCITEX_DIR are inside RUNNER_TEMP and HOME is
#           not the account's passwd home.
#
# Caches stay warm through explicit, CI-owned directories, never the account's
# ~/.cache: CI_SCRATCH_ROOT (runner .env) or <account home>/.cache/scitex-ci.
# That is the same root the SIF drivers use for their one shared uv cache per
# host, so CI_SCRATCH_ROOT is pinned to it before HOME changes. Values already
# set by the runner or the caller (UV_CACHE_DIR, PIP_CACHE_DIR,
# CI_SCRATCH_ROOT) are kept.
#
# GitHub-hosted runners are ephemeral VMs; the script does nothing there.
set -euo pipefail

mode="${1:?usage: job-home.sh setup|verify}"

if [ "${JOB_HOME_RUNNER_ENVIRONMENT:-}" != "self-hosted" ]; then
  echo "job-home: ${JOB_HOME_RUNNER_ENVIRONMENT:-unknown} runner; HOME is the ephemeral VM's, unchanged."
  exit 0
fi

temp="${RUNNER_TEMP:?RUNNER_TEMP is required}"
temp="$(realpath -e -- "$temp")"
account_home="$(getent passwd "$(id -u)" | cut -d: -f6)"
if [ -z "$account_home" ]; then
  echo "::error title=job-home::No passwd home for uid $(id -u)."
  exit 1
fi

inside_temp() {
  local resolved
  resolved="$(realpath -m -- "$1")"
  case "$resolved" in
    "$temp"/*) return 0 ;;
    *) return 1 ;;
  esac
}

case "$mode" in
  setup)
    ci_root="${CI_SCRATCH_ROOT:-$account_home/.cache/scitex-ci}"
    case "$ci_root" in
      /*) ;;
      *) echo "::error title=job-home::CI_SCRATCH_ROOT must be absolute: $ci_root"; exit 1 ;;
    esac
    umask 077
    job_home="$(mktemp -d "$temp/job-home.XXXXXXXX")"
    mkdir -p "$job_home/.config" "$job_home/.cache" "$job_home/.local/share" \
      "$job_home/.local/state" "$job_home/.scitex"
    {
      printf 'HOME=%s\n' "$job_home"
      printf 'XDG_CONFIG_HOME=%s\n' "$job_home/.config"
      printf 'XDG_CACHE_HOME=%s\n' "$job_home/.cache"
      printf 'XDG_DATA_HOME=%s\n' "$job_home/.local/share"
      printf 'XDG_STATE_HOME=%s\n' "$job_home/.local/state"
      printf 'SCITEX_DIR=%s\n' "$job_home/.scitex"
      printf 'CI_SCRATCH_ROOT=%s\n' "$ci_root"
      printf 'UV_CACHE_DIR=%s\n' "${UV_CACHE_DIR:-$ci_root/uv-cache}"
      printf 'PIP_CACHE_DIR=%s\n' "${PIP_CACHE_DIR:-$ci_root/pip-cache}"
    } >> "${GITHUB_ENV:?GITHUB_ENV is required}"
    echo "job-home: HOME=$job_home (account home $account_home is not used)"
    echo "job-home: caches UV_CACHE_DIR=${UV_CACHE_DIR:-$ci_root/uv-cache} PIP_CACHE_DIR=${PIP_CACHE_DIR:-$ci_root/pip-cache}"
    ;;
  verify)
    home="${HOME:?HOME is unset}"
    if [ "$(realpath -m -- "$home")" = "$(realpath -m -- "$account_home")" ] || ! inside_temp "$home"; then
      echo "::error title=job-home::HOME=$home is not a job-owned directory under $temp (account home: $account_home)."
      exit 1
    fi
    if ! inside_temp "${SCITEX_DIR:?SCITEX_DIR is unset}"; then
      echo "::error title=job-home::SCITEX_DIR=$SCITEX_DIR is not under $temp."
      exit 1
    fi
    if [ "$(realpath -m -- ~)" != "$(realpath -m -- "$home")" ]; then
      echo "::error title=job-home::~ does not expand to HOME=$home."
      exit 1
    fi
    echo "job-home: verified HOME=$home SCITEX_DIR=$SCITEX_DIR"
    ;;
  *)
    echo "::error title=job-home::unknown mode: $mode"
    exit 1
    ;;
esac
