#!/bin/bash
# alpha-1 preflight for ONE attempt. Read-only; never prompts for or
# automates a password (the only privileged action of the formal harness is
# `sudo -n tfg-set-netem` in run_formal.sh). Usage: formal_preflight.sh <image id>
# Exit 0 iff every check passed. Adapted from the audited queue-count preflight.
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/formal_lib.sh"
IMG="${1:?image id}"

FAILS=0
pass() { echo "PASS  $*"; }
fail() { echo "FAIL  $*"; FAILS=$((FAILS + 1)); }
info() { echo "INFO  $*"; }

echo "== alpha-1 preflight $(utc) image=$IMG =="
info "host=$(hostname) virt=$(systemd-detect-virt 2>/dev/null || echo unknown) nproc=$(nproc) loadavg=$(cut -d' ' -f1-3 /proc/loadavg)"
info "git branch=$(git -C "$RTT_ROOT" branch --show-current) head=$(git -C "$RTT_ROOT" rev-parse --short HEAD)"
for t in qemu-system-arm tmux iperf python3 tc ping stdbuf ss; do
  command -v "$t" >/dev/null 2>&1 && pass "tool $t" || fail "tool $t missing"
done
IPV="$(iperf -v 2>&1 | head -1)"
echo "$IPV" | grep -q "iperf version 2\." && pass "host receiver is iperf 2.x ($IPV)" || fail "host iperf is not 2.x: $IPV"

if ip link show tap0 >/dev/null 2>&1; then
  pass "tap0 exists"
  ip link show tap0 | head -1 | grep -q "[<,]UP[,>]" && pass "tap0 administratively UP" || fail "tap0 not UP"
  ip -4 addr show dev tap0 | grep -q "inet $HOST_IP/24" && pass "tap0 has $HOST_IP/24" || fail "tap0 lacks $HOST_IP/24"
  TT="$(ip tuntap show 2>/dev/null | grep '^tap0:' || true)"
  echo "$TT" | grep -q persist && echo "$TT" | grep -qE "user $(id -u)\b" \
    && pass "tap0 persistent, owned by uid $(id -u)" || fail "tap0 not a persistent tap of uid $(id -u): '$TT'"
  info "tap0 qdisc: $(tc qdisc show dev tap0 2>&1 | tr '\n' ' ')"
else
  fail "tap0 does not exist (B5). One-time manual setup (interactive sudo, not automated):"
  echo "        sudo ip tuntap add dev tap0 mode tap user $(id -un)"
  echo "        sudo ip link set tap0 up"
  echo "        sudo ip addr add $HOST_IP/24 dev tap0"
fi
sudo -n -l 2>/dev/null | grep -q "NOPASSWD: /usr/local/sbin/tfg-set-netem" \
  && pass "passwordless netem wrapper available" || fail "sudo -n tfg-set-netem not available"

f="$FX_IMG/$IMG.elf"; want="$(registered_image_sha "$IMG")"
[ -f "$f" ] && [ -n "$want" ] && [ "$(sha "$f")" = "$want" ] \
  && pass "image $IMG present, sha256 matches $FX_BUILDS/$IMG/sha256.txt" || fail "image $IMG missing or not the registered build"
[ -f "$BSP_DIR/sd.bin" ] && pass "sd.bin present" || fail "sd.bin missing"
DEP="$("$EXP_DIR/deps/check_deps.sh" 2>&1 | head -1)"
echo "$DEP" | grep -q '^PASS' && pass "deps: ${DEP#PASS  }" || fail "deps: $DEP"
git -C "$RTT_ROOT" diff --quiet HEAD -- bsp/qemu-vexpress-a9/rtconfig.h bsp/qemu-vexpress-a9/.config \
  && pass "rtconfig.h/.config equal HEAD (no build in progress)" || fail "rtconfig.h/.config differ from HEAD"

pgrep -x qemu-system-arm >/dev/null && fail "qemu-system-arm already running" || pass "no QEMU running"
pgrep -x scons >/dev/null && fail "scons running" || pass "no build running"
pgrep -f "hostmon.py" >/dev/null && fail "a hostmon.py is already running" || pass "no hostmon running"
tmux has-session -t "$FX_SESSION" 2>/dev/null && fail "tmux session $FX_SESSION exists" || pass "no stale $FX_SESSION session"
tmux has-session -t fx_srv 2>/dev/null && fail "tmux session fx_srv exists" || pass "no stale fx_srv session"
[ -z "$(ss -Hltn "sport = :$IPERF_PORT" 2>/dev/null)" ] && pass "port $IPERF_PORT free" || fail "something listens on $IPERF_PORT"
pgrep -fa "iperf -c|iperf3 -c" >/dev/null && fail "an iperf client is running" || pass "no iperf client running"
EST="$(ss -Htn state established 2>/dev/null | grep -E ':(5001|5201)\b' || true)"
[ -z "$EST" ] && pass "no established iperf/iperf3 connections" || fail "established benchmark connections: $EST"
info "iperf3 daemon (system service, idle, port 5201, not used): $(pgrep -fa 'iperf3 --server' | head -1 || echo none)"
info "vscode-server processes: $(pgrep -fc vscode-server || true)"
info "top CPU: $(ps -eo pcpu,comm --sort=-pcpu | sed -n 2,6p | tr -s ' ' | tr '\n' ';')"
echo "== preflight: $FAILS failure(s) =="
[ "$FAILS" -eq 0 ]
