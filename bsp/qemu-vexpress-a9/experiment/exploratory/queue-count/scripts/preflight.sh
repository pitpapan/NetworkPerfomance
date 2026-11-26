#!/bin/bash
# Preflight for the EXPLORATORY queue-count pilot. Read-only except for its
# own report on stdout. Never prompts for or automates a password; the only
# privileged action this pilot ever takes is `sudo -n tfg-set-netem` in
# run_attempt.sh, and this script only checks that it is available.
# Usage: preflight.sh            (exit 0 = every check passed)
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/qp_lib.sh"

FAILS=0
pass() { echo "PASS  $*"; }
fail() { echo "FAIL  $*"; FAILS=$((FAILS + 1)); }
info() { echo "INFO  $*"; }

echo "== queue-count pilot preflight $(utc) =="
info "host=$(hostname) virt=$(systemd-detect-virt 2>/dev/null || echo unknown) nproc=$(nproc) loadavg=$(cut -d' ' -f1-3 /proc/loadavg)"
info "git branch=$(git -C "$RTT_ROOT" branch --show-current) head=$(git -C "$RTT_ROOT" rev-parse --short HEAD)"

for t in qemu-system-arm tmux iperf python3 tc ping stdbuf arm-none-eabi-nm patch ss; do
  command -v "$t" >/dev/null 2>&1 && pass "tool $t" || fail "tool $t missing"
done
IPV="$(iperf -v 2>&1 | head -1)"
echo "$IPV" | grep -q "iperf version 2\." && pass "host receiver is iperf 2.x ($IPV)" || fail "host iperf is not 2.x: $IPV"

# tap0 (blocking problem B5 in docs/tfg_evidence/11_open_problems.md)
if ip link show tap0 >/dev/null 2>&1; then
  pass "tap0 exists"
  ip link show tap0 | head -1 | grep -q "[<,]UP[,>]" && pass "tap0 administratively UP" || fail "tap0 is not UP (needs: sudo ip link set tap0 up)"
  ip -4 addr show dev tap0 | grep -q "inet $HOST_IP/24" && pass "tap0 has $HOST_IP/24" || fail "tap0 lacks $HOST_IP/24 (needs: sudo ip addr add $HOST_IP/24 dev tap0)"
  TT="$(ip tuntap show 2>/dev/null | grep '^tap0:' || true)"
  if echo "$TT" | grep -q "persist" && echo "$TT" | grep -qE "user $(id -u)\b"; then
    pass "tap0 is persistent and owned by uid $(id -u) ($TT)"
  else
    fail "tap0 is not a persistent tap owned by uid $(id -u) ('$TT'); QEMU cannot attach unprivileged"
  fi
  info "tap0 qdisc: $(tc qdisc show dev tap0 2>&1 | tr '\n' ' ')"
else
  fail "tap0 does not exist (B5). Manual one-time setup required (interactive sudo):"
  echo "        sudo ip tuntap add dev tap0 mode tap user $(id -un)"
  echo "        sudo ip link set tap0 up"
  echo "        sudo ip addr add $HOST_IP/24 dev tap0"
fi

if sudo -n -l 2>/dev/null | grep -q "NOPASSWD: /usr/local/sbin/tfg-set-netem"; then
  pass "passwordless netem wrapper available (sudo -n /usr/local/sbin/tfg-set-netem)"
else
  fail "sudo -n tfg-set-netem is not available without a password"
fi

for id in A1 A2 A3 A4; do
  f="$QP_IMG/$id.elf"; r="$QP_RAW/builds/$id/sha256.txt"
  if [ -f "$f" ] && [ -f "$r" ] && [ "$(sha "$f")" = "$(grep -oP '^archived_elf_sha256=\K\S+' "$r")" ]; then
    pass "image $id present, sha256 matches build record"
  else
    fail "image $id missing or does not match $r"
  fi
done
[ -f "$BSP_DIR/sd.bin" ] && pass "sd.bin present" || fail "sd.bin missing"

if (check_iperf_hooks "$IPERF_C") 2>/dev/null; then
  pass "iperf.c carries the 3 instr hooks (N5); state=$(iperf_state)"
else
  fail "iperf.c instr hooks not intact (N5)"
fi
git -C "$RTT_ROOT" diff --quiet HEAD -- bsp/qemu-vexpress-a9/rtconfig.h bsp/qemu-vexpress-a9/.config \
  && pass "rtconfig.h/.config equal HEAD (no build in progress)" || fail "rtconfig.h/.config differ from HEAD"

pgrep -x qemu-system-arm >/dev/null && fail "qemu-system-arm already running" || pass "no QEMU running"
pgrep -x scons >/dev/null && fail "scons running" || pass "no build running"
pgrep -f "hostmon.py" >/dev/null && fail "a hostmon.py is already running" || pass "no hostmon running"
[ -z "$(ss -Hltn "sport = :$IPERF_PORT" 2>/dev/null)" ] && pass "port $IPERF_PORT free" || fail "something listens on $IPERF_PORT"
pgrep -fa "iperf -c|iperf3 -c" >/dev/null && fail "an iperf client is running" || pass "no iperf client running"
EST="$(ss -Htn state established 2>/dev/null | grep -E ':(5001|5201)\b' || true)"
[ -z "$EST" ] && pass "no established iperf/iperf3 connections" || fail "established benchmark connections: $EST"
info "iperf3 daemon (system service, idle, not used by this pilot): $(pgrep -fa 'iperf3 --server' | head -1 || echo none)"
info "top CPU: $(ps -eo pcpu,comm --sort=-pcpu | sed -n 2,6p | tr -s ' ' | tr '\n' ';')"

echo "== preflight: $FAILS failure(s) =="
[ "$FAILS" -eq 0 ]
