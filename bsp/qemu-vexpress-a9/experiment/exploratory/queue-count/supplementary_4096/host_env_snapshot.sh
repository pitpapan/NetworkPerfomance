#!/bin/bash
# Host-environment snapshot for the supplementary 4096-B comparison
# (supplementary_4096/protocol.md, criteria C1/C2). Read-only: it only reads
# /proc, ps, pgrep and tc and writes one new file. Never kills anything.
# Usage: host_env_snapshot.sh <run_id> <pre|post>
# Exit 0 iff no ~/.vscode-server process is running (C1); the file is written
# either way.
set -uo pipefail
RID="${1:?run_id}"; WHEN="${2:?pre|post}"
[[ "$WHEN" =~ ^(pre|post)$ ]] || { echo "pre|post" >&2; exit 2; }
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../../../../../.." && pwd)"
OUTD="$ROOT/docs/tfg_evidence/raw_logs/queue_count_pilot/supplementary_4096/host_env"
OUT="$OUTD/${RID}_${WHEN}.txt"
mkdir -p "$OUTD"
[ -e "$OUT" ] && { echo "$OUT exists; refusing to overwrite" >&2; exit 2; }
VSC="$(pgrep -af '\.vscode-server' || true)"
{
  echo "run_id=$RID"; echo "when=$WHEN"
  echo "utc=$(date -u +%Y-%m-%dT%H:%M:%S.%3NZ)"
  echo "boot_id=$(cat /proc/sys/kernel/random/boot_id)"
  echo "uptime_s=$(cut -d' ' -f1 /proc/uptime)"
  echo "loadavg=$(cat /proc/loadavg)"
  echo "git_head=$(git -C "$ROOT" rev-parse HEAD)"
  echo "git_dirty=$(git -C "$ROOT" status --porcelain --untracked-files=no | wc -l)"
  echo "vscode_server_process_count=$(printf '%s' "$VSC" | grep -c . || true)"
  echo "-- vscode-server processes"; [ -n "$VSC" ] && echo "$VSC" || echo "none"
  echo "-- claude processes (pid ppid stat etimes args)"; ps -o pid=,ppid=,stat=,etimes=,args= -C claude || echo "none"
  echo "-- package/build activity"; pgrep -af 'apt-get|apt.systemd|/usr/bin/apt |dpkg|unattended-upgrade |packagekitd|scons|cc1|arm-none-eabi-gcc' || echo "none"
  echo "-- tap0 qdisc"; tc qdisc show dev tap0 2>&1
  echo "-- logged-in sessions"; who
  echo "-- all processes (by CPU)"; ps -eo pid,ppid,etimes,stat,pcpu,rss,comm,args --sort=-pcpu | cut -c1-220
} > "$OUT" 2>&1
echo "$OUT"
[ -z "$VSC" ]
