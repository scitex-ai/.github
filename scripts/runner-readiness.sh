#!/usr/bin/env bash
# Runner readiness check: run ON THE HOST, as the runner account, before a
# self-hosted runner gets organization labels or joins the "Organization"
# runner group. Read-only: it reports, it never fixes. Exit 0 only when every
# check passes.
#
#   bash scripts/runner-readiness.sh [--labels scitex-org-cpu,scitex-docker,...] RUNNER_DIR...
#
# RUNNER_DIR is each runner's install dir (the one holding .runner and run.sh).
# --labels is the label set the runners will carry; label-specific checks
# (docker for scitex-docker, apptainer for SIF lanes) follow from it.
#
# See docs/runner-readiness.md for what each check protects against.
set -uo pipefail

labels=""
dirs=()
while [ $# -gt 0 ]; do
  case "$1" in
    --labels) labels="${2:-}"; shift 2 ;;
    --labels=*) labels="${1#--labels=}"; shift ;;
    -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
    *) dirs+=("$1"); shift ;;
  esac
done

fails=0
pass() { printf 'PASS  %s\n' "$1"; }
fail() { printf 'FAIL  %s\n' "$1"; fails=$((fails + 1)); }
has_label() { case ",$labels," in *",$1,"*) return 0 ;; *) return 1 ;; esac; }
min_free_gib=${READINESS_MIN_FREE_GIB:-20}

account_home="${READINESS_ACCOUNT_HOME:-$(getent passwd "$(id -u)" | cut -d: -f6)}"

# 1. Account state that jobs used to see through HOME. Jobs now get a
#    job-owned HOME (.github/actions/job-home), but agents and tools on the
#    host still read these, and a dangling link here is how an import-time
#    mkdir failed every PR on one host.
dangling=()
if [ -d "$account_home/.scitex" ]; then
  for l in "$account_home"/.scitex/*; do
    if [ -L "$l" ] && [ ! -e "$l" ]; then dangling+=("$(basename "$l")"); fi
  done
fi
if [ ${#dangling[@]} -eq 0 ]; then
  pass "no dangling ~/.scitex/* symlinks"
else
  fail "dangling ~/.scitex/* symlinks (create their targets): ${dangling[*]}"
fi

# 2. Toolchain every native job assumes.
for tool in git curl tar bash python3; do
  if command -v "$tool" >/dev/null 2>&1; then pass "tool $tool"; else fail "tool $tool missing"; fi
done

# 3. Label-dependent capabilities.
if has_label scitex-docker || has_label docker; then
  if command -v docker >/dev/null 2>&1 && id -nG | tr ' ' '\n' | grep -qx docker; then
    pass "docker binary + docker group (label scitex-docker or docker)"
  else
    fail "labels scitex-docker and docker require the docker binary and docker group membership"
  fi
fi
if has_label scitex-ci || has_label scitex-sif; then
  if command -v apptainer >/dev/null 2>&1; then pass "apptainer (SIF lanes)"; else fail "apptainer missing for SIF lanes"; fi
fi

# 4. Disk: the runner temp and caches live under the runner dirs and CI root.
for mount in / /scratch; do
  [ -d "$mount" ] || continue
  free_gib=$(df -P -BG -- "$mount" | awk 'NR==2 {gsub("G","",$4); print $4}')
  if [ "${free_gib:-0}" -ge "$min_free_gib" ]; then
    pass "free space on $mount: ${free_gib}G (>= ${min_free_gib}G)"
  else
    fail "free space on $mount: ${free_gib}G (< ${min_free_gib}G)"
  fi
done

# 5. Per-runner configuration.
if [ ${#dirs[@]} -eq 0 ]; then
  fail "no RUNNER_DIR given; pass each runner's install dir"
fi
for dir in "${dirs[@]}"; do
  name="$(basename "$dir")"
  if [ ! -f "$dir/.runner" ] || [ ! -x "$dir/run.sh" ]; then
    fail "$name: not a configured runner dir (.runner/run.sh missing)"
    continue
  fi
  envf="$dir/.env"
  for key in RUNNER_TOOL_CACHE AGENT_TOOLSDIRECTORY; do
    if [ -f "$envf" ] && grep -q "^$key=" "$envf"; then
      pass "$name: .env sets $key (per-runner tool cache)"
    else
      fail "$name: .env lacks $key; runners would share one mutable tool cache"
    fi
  done
  root="$(grep -s '^CI_SCRATCH_ROOT=' "$envf" | tail -n1 | cut -d= -f2-)"
  if [ -n "$root" ]; then
    if [[ "$root" = /* ]] && [ -d "$root" ] && [ -w "$root" ] && [ ! -L "$root" ]; then
      pass "$name: CI_SCRATCH_ROOT=$root is an absolute writable directory"
    else
      fail "$name: CI_SCRATCH_ROOT=$root must be an absolute, writable, non-symlink directory"
    fi
  fi
  # `systemctl show` expands template specifiers (%i, %h); `cat` does not.
  unit=""
  exec_start=""
  while read -r u; do
    if [ "$(systemctl --user show -p WorkingDirectory --value "$u" 2>/dev/null)" = "$dir" ]; then
      unit="$u"
      exec_start="$(systemctl --user show -p ExecStart --value "$u" 2>/dev/null)"
      break
    fi
  done < <(systemctl --user list-units --all --plain --no-legend 2>/dev/null \
    | awk '{print $1}' | grep -E '^actions-runner.*\.service$')
  if [ -z "$unit" ]; then
    fail "$name: no systemd --user actions-runner unit has WorkingDirectory=$dir"
  elif [[ "$exec_start" == *"path=/usr/bin/env "*"argv[]=/usr/bin/env -i "* ]]; then
    pass "$name: $unit starts the runner with an allowlisted environment (env -i)"
  else
    fail "$name: $unit does not start the runner with env -i; jobs inherit the user manager's environment"
  fi
done

printf '\n%s\n' "$([ "$fails" -eq 0 ] && echo READY || echo "NOT READY: $fails check(s) failed")"
[ "$fails" -eq 0 ]
