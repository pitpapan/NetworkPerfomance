#!/bin/bash
# Shared definitions for the EXPLORATORY queue-count pilot scripts.
# Sourced, never executed. See ../protocol.md and ../README.md.
#
# Nothing here touches the formal Phase 1 artefacts
# (experiment/manifest.yaml, run_matrix.csv, results.csv, set_config.sh
# presets, raw_logs outside queue_count_pilot/).

QP_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
QP_DIR="$(cd "$QP_SCRIPT_DIR/.." && pwd)"
BSP_DIR="$(cd "$QP_DIR/../../.." && pwd)"
RTT_ROOT="$(cd "$BSP_DIR/../.." && pwd)"
QP_RAW="$RTT_ROOT/docs/tfg_evidence/raw_logs/queue_count_pilot"
QP_IMG="$QP_DIR/images"                     # *.elf are gitignored; hashes are tracked
FORMAL_SCRIPTS="$BSP_DIR/experiment/scripts"

IPERF_C="$BSP_DIR/packages/netutils-latest/iperf/iperf.c"
NETUTILS_DIR="$BSP_DIR/packages/netutils-latest"
NETUTILS_UPSTREAM_COMMIT="b77ba3f80f7ab48f7ec22685d495daa7bbffeb44"
SHA_IPERF_UPSTREAM="06fa3a45c2be154906fea00059622e8c68543168c74a99f177c703ba205e20c1"
SHA_IPERF_PREPILOT="0f978aaa7bbb3e421b3aa9faca4ef72a441b4b6c0a2aa31fb933a56de33a044c"  # + 3 instr hooks (N5)
SHA_IPERF_QPILOT="077694f058548b846a74a753b074df0507511f90b626f017aab019b223c26cfa"    # + gated pilot edits
PATCH_PREPILOT_TO_QPILOT="$QP_DIR/patches/netutils-iperf_prepilot_to_qpilot.patch"
PATCH_UPSTREAM_TO_PREPILOT="$QP_DIR/patches/netutils-iperf_upstream-b77ba3f_to_prepilot.patch"

# Fixed across all cells (protocol.md "Fixed conditions").
QP_SND_BUF=32768
QP_SEG=96
QP_WND=2048
QP_MSS=1460
QP_DELAY_MS=100
QP_INTERVAL_MS=20
QP_DURATION_S=60
QP_DISCARD_S=3

HOST_IP=192.168.10.1
GUEST_IP=192.168.10.2
IPERF_PORT=5001

die() { echo "FATAL: $*" >&2; exit 1; }
log() { echo "[$(date -u +%Y-%m-%dT%H:%M:%S.%3NZ)] $*"; }
utc() { date -u +%Y-%m-%dT%H:%M:%S.%3NZ; }

# cell_params <A1|A2|A3|A4> -> sets QP_WRITE, QP_QUEUELEN
cell_params() {
  case "$1" in
    A1) QP_WRITE=4096; QP_QUEUELEN=44 ;;
    A2) QP_WRITE=4096; QP_QUEUELEN=88 ;;
    A3) QP_WRITE=32;   QP_QUEUELEN=44 ;;
    A4) QP_WRITE=32;   QP_QUEUELEN=88 ;;
    *) die "unknown cell/image id '$1' (A1|A2|A3|A4)" ;;
  esac
}

sha() { sha256sum "$1" | awk '{print $1}'; }

# The three hand-applied instr hooks (07_reproduction_notes.md, N5) must be
# present in every iperf.c state this pilot uses.
check_iperf_hooks() {
  local f="$1" n
  n="$(grep -c 'instr' "$f" || true)"
  [ "$n" = "3" ] || die "iperf.c instr hook count is $n, expected 3 ($f)"
  grep -q '^#include "instr.h"' "$f"                  || die "iperf.c: #include \"instr.h\" missing"
  grep -q 'instr_attach_client_socket(sock);' "$f"    || die "iperf.c: instr_attach_client_socket missing"
  grep -q 'instr_detach_client_socket(sock);' "$f"    || die "iperf.c: instr_detach_client_socket missing"
}

# Echo "prepilot" | "qpilot" | "unknown:<sha>"
iperf_state() {
  local s; s="$(sha "$IPERF_C")"
  case "$s" in
    "$SHA_IPERF_PREPILOT") echo prepilot ;;
    "$SHA_IPERF_QPILOT")   echo qpilot ;;
    *) echo "unknown:$s" ;;
  esac
}

apply_iperf_qpilot() {
  local st; st="$(iperf_state)"
  case "$st" in
    qpilot) : ;;
    prepilot) patch -s -p1 -d "$NETUTILS_DIR" < "$PATCH_PREPILOT_TO_QPILOT" \
                || die "could not apply $PATCH_PREPILOT_TO_QPILOT" ;;
    *) die "iperf.c is in an unexpected state ($st); refusing to patch it" ;;
  esac
  [ "$(iperf_state)" = "qpilot" ] || die "iperf.c is not the expected pilot version after patching"
  check_iperf_hooks "$IPERF_C"
}

restore_iperf_prepilot() {
  local st; st="$(iperf_state)"
  case "$st" in
    prepilot) : ;;
    qpilot) patch -s -R -p1 -d "$NETUTILS_DIR" < "$PATCH_PREPILOT_TO_QPILOT" \
              || die "could not reverse $PATCH_PREPILOT_TO_QPILOT" ;;
    *) die "iperf.c is in an unexpected state ($st); refusing to touch it" ;;
  esac
  [ "$(iperf_state)" = "prepilot" ] || die "iperf.c did not return to the pre-pilot version"
  check_iperf_hooks "$IPERF_C"
}

no_measurement_running() {
  if pgrep -x qemu-system-arm >/dev/null 2>&1; then
    die "qemu-system-arm is running: a measurement window may be open (CLAUDE.md: no concurrent builds)"
  fi
}

# ---------------------------------------------------------------------------
# QEMU / msh control over tmux. The console is captured with `tmux pipe-pane`
# started BEFORE QEMU is launched in the pane, so nothing (boot banner, long
# traces) can be lost to tmux scrollback -- the defect the 20 ms pilot hit
# (raw_logs/pilot_20ms/pilot20_L0_r50_1.execution.log, ANOMALY 2).
# ---------------------------------------------------------------------------
QP_SESSION="${QP_SESSION:-qpilot_qemu}"

# qemu_boot <elf> <console_log> <netmode: tap|user>
qemu_boot() {
  local elf="$1" logf="$2" mode="$3" net
  case "$mode" in
    tap)  net="-net nic -net tap,ifname=tap0,script=no,downscript=no" ;;
    user) net="-net nic -net user" ;;   # boot/selftest checks only: carries no pilot traffic
    *) die "qemu_boot: netmode must be tap|user" ;;
  esac
  tmux has-session -t "$QP_SESSION" 2>/dev/null && die "tmux session $QP_SESSION already exists"
  : > "$logf"
  tmux new-session -d -s "$QP_SESSION" -x 220 -y 50 -c "$BSP_DIR"
  tmux pipe-pane -o -t "$QP_SESSION" "cat >> '$logf'"
  sleep 0.3
  tmux send-keys -t "$QP_SESSION" -l "exec qemu-system-arm -M vexpress-a9 -kernel '$elf' -nographic -drive file=sd.bin,format=raw,if=sd -audio none $net"
  tmux send-keys -t "$QP_SESSION" Enter
}

qemu_pid() { pgrep -x qemu-system-arm | head -1; }

qemu_quit() {
  if tmux has-session -t "$QP_SESSION" 2>/dev/null; then
    tmux send-keys -t "$QP_SESSION" C-a x
    local i
    for i in $(seq 1 30); do pgrep -x qemu-system-arm >/dev/null || break; sleep 0.2; done
    tmux kill-session -t "$QP_SESSION" 2>/dev/null || true
  fi
  pgrep -x qemu-system-arm >/dev/null && { pkill -x qemu-system-arm; sleep 1; }
  pgrep -x qemu-system-arm >/dev/null && die "qemu-system-arm did not exit"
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

# msh <cmd> : type one command at the RT-Thread msh prompt
msh() {
  tmux send-keys -t "$QP_SESSION" -l "$1"
  tmux send-keys -t "$QP_SESSION" Enter
}

# msh_expect <log> <cmd> <ERE> <timeout_s> : send and wait for a response after it
msh_expect() {
  local logf="$1" cmd="$2" re="$3" to="$4" off
  off="$(log_size "$logf")"
  msh "$cmd"
  wait_log "$logf" "$off" "$re" "$to"
}

# Verify tap0 netem is exactly one netem with the given delay and nothing else.
verify_netem() { # verify_netem <delay_ms> -> prints the qdisc line, rc 0/1
  local d="$1" line
  line="$(tc qdisc show dev tap0 2>&1 || true)"
  echo "$line"
  echo "$line" | grep -q "^qdisc netem" || return 1
  echo "$line" | grep -q "delay ${d}ms" || return 1
  [ "$(echo "$line" | wc -l)" = "1" ] || return 1
  local bad
  for bad in jitter loss rate duplicate reorder corrupt slot; do
    echo "$line" | grep -qi "$bad" && return 1
  done
  return 0
}

tap0_stats() { # one key=value line per counter
  local f
  for f in rx_packets rx_bytes rx_dropped rx_errors tx_packets tx_bytes tx_dropped tx_errors; do
    echo "$f=$(cat /sys/class/net/tap0/statistics/$f 2>/dev/null || echo NA)"
  done
}

# Amendment 02 (protocol_amendment_02.md) dual-clock stop condition.
# stop_conditions <host_csv> <console_log> <offset_before_iperf_c>
# Prints "host_end=<s> guest_reports=<n>"; returns 0 iff the host CSV has a
# per-second row ending at >= 60.0 s AND the guest has printed >= 12 of its own
# 5-second "iperfcNN: x Mbps!" client reports since `iperf -c` (>= 60 guest-s).
QP_STOP_HOST_S=60.0
QP_STOP_GUEST_REPORTS=12
stop_conditions() {
  local csv="$1" con="$2" off="$3" he gr
  he="$(awk -F, '
      NF>=9 { split($7,t,"-"); if (t[2]-t[1] <= 1.6 && t[2]+0 > m) m = t[2]+0 }
      NF==6 { split($4,t,"-"); if (t[2]-t[1] <= 1.6 && t[2]+0 > m) m = t[2]+0 }
      END { printf "%.1f", m+0 }' "$csv" 2>/dev/null || echo 0.0)"
  gr="$(tail -c +"$((off + 1))" "$con" | tr -d '\r' | sed 's/\x1b\[[0-9;]*m//g' \
        | grep -cE 'iperfc[0-9]+: [0-9]+\.[0-9]+ Mbps!' || true)"
  echo "host_end=$he guest_reports=$gr"
  awk -v h="$he" -v g="$gr" -v H="$QP_STOP_HOST_S" -v G="$QP_STOP_GUEST_REPORTS" \
      'BEGIN { exit !(h + 0 >= H + 0 && g + 0 >= G + 0) }'
}
