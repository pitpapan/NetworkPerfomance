#!/bin/bash
# Shared definitions for the alpha-1 formal runner (run_formal.sh) and its
# preflight. Sourced, never executed. Protocol: experiment/alpha_protocol.md.
#
# Adapted from the audited exploratory harness (queue-count study,
# 2733eeb:bsp/qemu-vexpress-a9/experiment/exploratory/queue-count/scripts/qp_lib.sh):
# console capture with `tmux pipe-pane` started before QEMU, msh helpers, the
# dual-clock stop condition. Not taken from it: the 32-byte workload, the
# qpilot images/self-test, the segment-pool setting, the GO/STOP logic.

FX_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BSP_DIR="$(cd "$FX_SCRIPT_DIR/../.." && pwd)"
RTT_ROOT="$(cd "$BSP_DIR/../.." && pwd)"
EXP_DIR="$BSP_DIR/experiment"
MATRIX_CSV="$EXP_DIR/run_matrix.csv"

# Dataset (alpha_protocol.md section 9, 2026-11-30). `formal_alpha` is the
# archived alpha-1 campaign (114/114 slots filled): it is CLOSED, its ledger and
# collector rows stay in experiment/, and run_formal.sh / the campaign driver
# refuse to add attempts to it. A NEW dataset is selected with
# FX_DATASET=<name> and keeps everything (builds, attempts, ledger, collector
# rows, completion markers, checkpoint) under docs/tfg_evidence/raw_logs/<name>/
# and its images under experiment/images/<name>/; it never touches alpha-1.
FX_DATASET="${FX_DATASET:-formal_alpha}"
[[ "$FX_DATASET" =~ ^[A-Za-z0-9_]{1,40}$ ]] || { echo "FATAL: FX_DATASET must match [A-Za-z0-9_]{1,40}" >&2; exit 1; }
export FX_DATASET
FX_RAW="$RTT_ROOT/docs/tfg_evidence/raw_logs/$FX_DATASET"
FX_BUILDS="$FX_RAW/builds"
FX_ATTEMPTS="$FX_RAW/attempts"
if [ "$FX_DATASET" = "formal_alpha" ]; then
  FX_CLOSED=1
  FX_IMG="$EXP_DIR/images"                # *.elf gitignored; sha256 tracked in FX_BUILDS
  FX_RESULTS="$EXP_DIR/results.csv"
  FX_READINESS_RESULTS="$EXP_DIR/readiness_results.csv"
  FX_MARKERS="$EXP_DIR/results"
else
  FX_CLOSED=0
  FX_IMG="$EXP_DIR/images/$FX_DATASET"
  FX_RESULTS="$FX_RAW/results.csv"
  FX_READINESS_RESULTS="$FX_RAW/readiness_results.csv"
  FX_MARKERS="$FX_RAW/markers"
fi

# Version written into NEW attempts. alpha-1.1 = alpha-1 plus the post-transfer
# guest/host connection cross-check (section 9). Archived attempts keep the
# version in their own meta.txt and are classified under it.
PROTOCOL_VERSION="alpha-1.1"
FX_INTERVAL_MS=20
FX_INTERVAL_TICKS=2
FX_STOP_HOST_S=60.0
FX_STOP_GUEST_REPORTS=12
FX_WATCHDOG_S=180
HOST_IP=192.168.10.1
GUEST_IP=192.168.10.2
IPERF_PORT=5001

die() { echo "FATAL: $*" >&2; exit 1; }
log() { echo "[$(date -u +%Y-%m-%dT%H:%M:%S.%3NZ)] $*"; }
utc() { date -u +%Y-%m-%dT%H:%M:%S.%3NZ; }
sha() { sha256sum "$1" | awk '{print $1}'; }

# config_image <L0|L1|L2|STOCK|PINNED> -> image id (PINNED uses the L0 image:
# identical configuration 8196/44/44, alpha_protocol.md section 6)
config_image() {
  case "$1" in
    L0|PINNED) echo L0 ;;
    L1) echo L1 ;;
    L2) echo L2 ;;
    STOCK) echo STOCK ;;
    *) die "unknown config '$1'" ;;
  esac
}

# config_params <cfg> -> "snd_buf queuelen seg"
config_params() {
  case "$1" in
    L0|PINNED) echo "8196 44 44" ;;
    L1) echo "16384 44 44" ;;
    L2) echo "32768 44 44" ;;
    STOCK) echo "8196 22 40" ;;
    *) die "unknown config '$1'" ;;
  esac
}

registered_image_sha() { # registered_image_sha <image id>
  grep -oP '^archived_elf_sha256=\K\S+' "$FX_BUILDS/$1/sha256.txt" 2>/dev/null || true
}

no_measurement_running() {
  pgrep -x qemu-system-arm >/dev/null 2>&1 && die "qemu-system-arm is running (measurement window may be open)"
  return 0
}

# ---------------------------------------------------------------------------
# QEMU / msh control over tmux. The console is captured with `tmux pipe-pane`
# started BEFORE QEMU is launched in the pane, so nothing is lost to scrollback.
# ---------------------------------------------------------------------------
FX_SESSION="${FX_SESSION:-fx_qemu}"
FX_QEMU_PID=""

# qemu_boot <elf> <console_log>
qemu_boot() {
  local elf="$1" logf="$2"
  tmux has-session -t "$FX_SESSION" 2>/dev/null && die "tmux session $FX_SESSION already exists"
  : > "$logf"
  tmux new-session -d -s "$FX_SESSION" -x 220 -y 50 -c "$BSP_DIR"
  tmux pipe-pane -o -t "$FX_SESSION" "cat >> '$logf'"
  sleep 0.3
  tmux send-keys -t "$FX_SESSION" -l "exec qemu-system-arm -M vexpress-a9 -kernel '$elf' -nographic -drive file=sd.bin,format=raw,if=sd -audio none -net nic -net tap,ifname=tap0,script=no,downscript=no"
  tmux send-keys -t "$FX_SESSION" Enter
}

# The QEMU process launched in THIS attempt's tmux pane: the pane's own process
# is exec'd into qemu-system-arm, so the pane pid is the QEMU pid. Verified by
# its /proc comm and its -kernel argument, never by the first pgrep match.
qemu_pid_of_session() {
  local elf="$1" p
  p="$(tmux display-message -p -t "$FX_SESSION" '#{pane_pid}' 2>/dev/null || true)"
  [ -n "$p" ] || return 1
  [ "$(cat /proc/$p/comm 2>/dev/null)" = "qemu-system-arm" ] || return 1
  tr '\0' ' ' < "/proc/$p/cmdline" | grep -qF -- "-kernel $elf " || return 1
  echo "$p"
}

qemu_quit() {
  if tmux has-session -t "$FX_SESSION" 2>/dev/null; then
    tmux send-keys -t "$FX_SESSION" C-a x
    local i
    for i in $(seq 1 30); do
      [ -n "$FX_QEMU_PID" ] && [ -d "/proc/$FX_QEMU_PID" ] || break
      sleep 0.2
    done
    tmux kill-session -t "$FX_SESSION" 2>/dev/null || true
  fi
  if [ -n "$FX_QEMU_PID" ] && [ -d "/proc/$FX_QEMU_PID" ] \
     && [ "$(cat /proc/$FX_QEMU_PID/comm 2>/dev/null)" = "qemu-system-arm" ]; then
    kill "$FX_QEMU_PID"; sleep 1
  fi
  if [ -n "$FX_QEMU_PID" ] && [ -d "/proc/$FX_QEMU_PID" ] \
     && [ "$(cat /proc/$FX_QEMU_PID/comm 2>/dev/null)" = "qemu-system-arm" ]; then
    die "this attempt's qemu-system-arm ($FX_QEMU_PID) did not exit"
  fi
  return 0
}

log_size() { stat -c %s "$1"; }

# wait_log <log> <offset> <ERE> <timeout_s> : wait for ERE to appear after byte offset
wait_log() {
  local logf="$1" off="$2" re="$3" to="$4" t0
  t0=$(date +%s)
  while :; do
    if tail -c +"$((off + 1))" "$logf" | tr -d '\r' | sed 's/\x1b\[[0-9;]*m//g' | grep -qE "$re"; then
      return 0
    fi
    [ $(( $(date +%s) - t0 )) -ge "$to" ] && return 1
    sleep 0.3
  done
}

msh() {
  tmux send-keys -t "$FX_SESSION" -l "$1"
  tmux send-keys -t "$FX_SESSION" Enter
}

msh_expect() { # msh_expect <log> <cmd> <ERE> <timeout_s>
  local logf="$1" cmd="$2" re="$3" to="$4" off
  off="$(log_size "$logf")"
  msh "$cmd"
  wait_log "$logf" "$off" "$re" "$to"
}

# ---------------------------------------------------------------------------
# netem. Only the approved wrapper changes it. Representation per delay:
#   >0 ms : exactly one line, "qdisc netem <h>: root ... delay <d>ms", and no
#           jitter/loss/rate/duplicate/reorder/corrupt/slot term;
#    0 ms : tfg-set-netem 0 DELETES the root qdisc; the kernel default
#           (/proc/sys/net/core/default_qdisc) is then root, and no netem
#           appears anywhere. A literal "delay 0ms" never exists.
# ---------------------------------------------------------------------------
verify_netem() { # verify_netem <delay_ms> -> prints the qdisc text, rc 0/1
  local d="$1" txt first defq bad
  txt="$(tc qdisc show dev tap0 2>&1 || true)"
  echo "$txt"
  [ "$(echo "$txt" | grep -c '^qdisc ')" = "1" ] || return 1
  first="$(echo "$txt" | grep '^qdisc ')"
  echo "$first" | grep -q ' root ' || return 1
  if [ "$d" = "0" ]; then
    defq="$(cat /proc/sys/net/core/default_qdisc 2>/dev/null || echo fq_codel)"
    echo "$txt" | grep -q netem && return 1
    echo "$first" | grep -q "^qdisc $defq " || return 1
    return 0
  fi
  echo "$first" | grep -q "^qdisc netem " || return 1
  echo "$first" | grep -qE " delay ${d}(\.0)?ms( |$)" || return 1
  for bad in jitter loss rate duplicate reorder corrupt slot; do
    echo "$first" | grep -qi "$bad" && return 1
  done
  return 0
}

set_netem() { # set_netem <delay_ms> : apply only if not already exactly right
  local d="$1"
  case "$d" in 0|50|100|200|500) ;; *) die "delay $d not permitted (0/50/100/200/500)" ;; esac
  if ! verify_netem "$d" >/dev/null; then
    sudo -n /usr/local/sbin/tfg-set-netem "$d" || return 1
  fi
  verify_netem "$d"
}

tap0_stats() {
  local f
  for f in rx_packets rx_bytes rx_dropped rx_errors tx_packets tx_bytes tx_dropped tx_errors; do
    echo "$f=$(cat /sys/class/net/tap0/statistics/$f 2>/dev/null || echo NA)"
  done
}

# Dual-clock stop condition (alpha_protocol.md section 4; reused from the
# queue-count amendment A02). stop_conditions <host_csv> <console_log> <offset>
# Prints "host_end=<s> guest_reports=<n>"; rc 0 iff host CSV has a per-second
# row ending at >= 60.0 s AND the guest printed >= 12 five-second client
# reports since `iperf -c` (>= 60 guest-s of transfer).
stop_conditions() {
  local csv="$1" con="$2" off="$3" he gr
  he="$(awk -F, '
      NF>=9 { split($7,t,"-"); if (t[2]-t[1] <= 1.6 && t[2]+0 > m) m = t[2]+0 }
      NF==6 { split($4,t,"-"); if (t[2]-t[1] <= 1.6 && t[2]+0 > m) m = t[2]+0 }
      END { printf "%.1f", m+0 }' "$csv" 2>/dev/null || echo 0.0)"
  gr="$(tail -c +"$((off + 1))" "$con" | tr -d '\r' | sed 's/\x1b\[[0-9;]*m//g' \
        | grep -cE 'iperfc[0-9]+: [0-9]+\.[0-9]+ Mbps!' || true)"
  echo "host_end=$he guest_reports=$gr"
  awk -v h="$he" -v g="$gr" -v H="$FX_STOP_HOST_S" -v G="$FX_STOP_GUEST_REPORTS" \
      'BEGIN { exit !(h + 0 >= H + 0 && g + 0 >= G + 0) }'
}
