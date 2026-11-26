#!/bin/bash
# Build ONE exploratory queue-count pilot firmware image and archive its
# build evidence. Usage: build_image.sh <A1|A2|A3|A4>
#
# This is the "exploratory wrapper" the plan requires instead of
# repurposing the frozen set_config.sh presets. It:
#   1. refuses to run while QEMU is up (measurement window) or while
#      rtconfig.h/.config differ from HEAD (never clobbers other work);
#   2. applies the gated pilot edits to the gitignored iperf.c from the
#      tracked patch (verifying the 3 instr hooks before and after);
#   3. sets RT_LWIP_TCP_SND_BUF/QUEUELEN/SEG_NUM/WND in BOTH rtconfig.h and
#      .config and appends a marked TFG_QPILOT block to rtconfig.h only
#      (TFG_QPILOT_* and INSTR_APP_WRITE_BYTES have no Kconfig symbol);
#   4. builds (scons -j2), failing on any warning/error;
#   5. verifies effective values with the compiler's own preprocessor
#      (dump_macros.sh, read-only reuse), iperf linked exactly once, the
#      pilot code actually linked, and the hooks compiled into lwIP;
#   6. archives log/macro dump/nm/size/sha256 under
#      docs/tfg_evidence/raw_logs/queue_count_pilot/builds/<id>/ and copies
#      the ELF to experiment/exploratory/queue-count/images/<id>.elf;
#   7. ALWAYS (trap) restores rtconfig.h, .config and iperf.c to their
#      pre-run state and verifies rtconfig.h/.config equal HEAD again.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/qp_lib.sh"

ID="${1:?Usage: build_image.sh <A1|A2|A3|A4>}"
cell_params "$ID"

cd "$BSP_DIR"
no_measurement_running
pgrep -x scons >/dev/null 2>&1 && die "another scons is running"
git -C "$RTT_ROOT" diff --quiet HEAD -- bsp/qemu-vexpress-a9/rtconfig.h bsp/qemu-vexpress-a9/.config \
  || die "rtconfig.h/.config differ from HEAD; refusing to edit them"

OUT="$QP_RAW/builds/$ID"
mkdir -p "$OUT" "$QP_IMG"
TMP="$(mktemp -d)"
cp rtconfig.h "$TMP/rtconfig.h"; cp .config "$TMP/dot.config"
IPERF_STATE_BEFORE="$(iperf_state)"

restore() {
  local rc=$?
  cp "$TMP/rtconfig.h" rtconfig.h; cp "$TMP/dot.config" .config
  if git -C "$RTT_ROOT" diff --quiet HEAD -- bsp/qemu-vexpress-a9/rtconfig.h bsp/qemu-vexpress-a9/.config; then
    echo "-- restored rtconfig.h/.config (== HEAD)"
  else
    echo "FATAL: rtconfig.h/.config do not match HEAD after restore" >&2; rc=1
  fi
  if [ "$IPERF_STATE_BEFORE" = "prepilot" ]; then (restore_iperf_prepilot) || rc=1; fi
  echo "-- iperf.c state now: $(iperf_state)"
  rm -rf "$TMP"
  exit $rc
}
trap restore EXIT

{
  echo "image=$ID write_bytes=$QP_WRITE tcp_snd_queuelen=$QP_QUEUELEN memp_num_tcp_seg=$QP_SEG tcp_snd_buf=$QP_SND_BUF tcp_wnd=$QP_WND"
  echo "built_utc=$(utc)"
  echo "git_head=$(git -C "$RTT_ROOT" rev-parse HEAD)"
  echo "git_branch=$(git -C "$RTT_ROOT" branch --show-current)"
  echo "git_status_short_begin"; git -C "$RTT_ROOT" status --short; echo "git_status_short_end"
  echo "iperf_c_state_before=$IPERF_STATE_BEFORE"
} > "$OUT/build_record.txt"

echo "== build_image: $ID (write=$QP_WRITE QUEUELEN=$QP_QUEUELEN SEG=$QP_SEG SND_BUF=$QP_SND_BUF WND=$QP_WND) =="
apply_iperf_qpilot
echo "iperf_c_sha256_built=$(sha "$IPERF_C")" >> "$OUT/build_record.txt"

sed -i -E "s/^#define RT_LWIP_TCP_SND_BUF [0-9]+/#define RT_LWIP_TCP_SND_BUF $QP_SND_BUF/" rtconfig.h
sed -i -E "s/^#define RT_LWIP_TCP_SND_QUEUELEN [0-9]+/#define RT_LWIP_TCP_SND_QUEUELEN $QP_QUEUELEN/" rtconfig.h
sed -i -E "s/^#define RT_LWIP_TCP_SEG_NUM [0-9]+/#define RT_LWIP_TCP_SEG_NUM $QP_SEG/" rtconfig.h
sed -i -E "s/^#define RT_LWIP_TCP_WND [0-9]+/#define RT_LWIP_TCP_WND $QP_WND/" rtconfig.h
sed -i -E "s/^CONFIG_RT_LWIP_TCP_SND_BUF=[0-9]+/CONFIG_RT_LWIP_TCP_SND_BUF=$QP_SND_BUF/" .config
sed -i -E "s/^CONFIG_RT_LWIP_TCP_SND_QUEUELEN=[0-9]+/CONFIG_RT_LWIP_TCP_SND_QUEUELEN=$QP_QUEUELEN/" .config
sed -i -E "s/^CONFIG_RT_LWIP_TCP_SEG_NUM=[0-9]+/CONFIG_RT_LWIP_TCP_SEG_NUM=$QP_SEG/" .config
sed -i -E "s/^CONFIG_RT_LWIP_TCP_WND=[0-9]+/CONFIG_RT_LWIP_TCP_WND=$QP_WND/" .config

# Marked pilot block, inserted before rtconfig.h's final include-guard #endif.
[ "$(tail -n 1 rtconfig.h)" = "#endif" ] || die "rtconfig.h does not end with its include-guard #endif"
python3 - "$ID" "$QP_WRITE" <<'PY'
import sys
img, wb = sys.argv[1], sys.argv[2]
lines = open("rtconfig.h").read().split("\n")
while lines and lines[-1] == "":
    lines.pop()
assert lines[-1] == "#endif"
block = [
    "/* >>> TFG_QPILOT exploratory block (experiment/exploratory/queue-count/scripts/build_image.sh).",
    " * NOT a formal Phase 1 configuration; removed again after this build. */",
    "#define TFG_QPILOT_DIAG 1",
    '#define TFG_QPILOT_IMAGE "%s"' % img,
    "#define TFG_QPILOT_WRITE_BYTES %s" % wb,
    "#define INSTR_APP_WRITE_BYTES %su" % wb,
    "/* <<< TFG_QPILOT */",
    "",
]
open("rtconfig.h", "w").write("\n".join(lines[:-1] + block + ["#endif", ""]))
PY

echo "-- rtconfig.h vs .config drift check"
drift=0
for pair in "RT_LWIP_TCP_SND_BUF:$QP_SND_BUF" "RT_LWIP_TCP_SND_QUEUELEN:$QP_QUEUELEN" \
            "RT_LWIP_TCP_SEG_NUM:$QP_SEG" "RT_LWIP_TCP_WND:$QP_WND"; do
  m="${pair%%:*}"; want="${pair##*:}"
  h="$(grep -oP "^#define $m \K[0-9]+" rtconfig.h || true)"
  c="$(grep -oP "^CONFIG_$m=\K[0-9]+" .config || true)"
  echo "  $m rtconfig.h=$h .config=$c want=$want"
  { [ "$h" = "$want" ] && [ "$c" = "$want" ]; } || { echo "FATAL: $m drift" >&2; drift=1; }
done
[ "$drift" -eq 0 ] || exit 1
git -C "$RTT_ROOT" diff --no-color -- bsp/qemu-vexpress-a9/rtconfig.h > "$OUT/rtconfig_h.diff"
git -C "$RTT_ROOT" diff --no-color -- bsp/qemu-vexpress-a9/.config    > "$OUT/dot_config.diff"

echo "-- scons -j2 -> $OUT/build.log"
set +e
scons -j2 > "$OUT/build.log" 2>&1
SCONS_RC=$?
set -e
tail -3 "$OUT/build.log"
[ "$SCONS_RC" -eq 0 ] || die "scons failed (rc=$SCONS_RC), see $OUT/build.log"
if grep -qiE "warning|error" "$OUT/build.log"; then
  grep -iE "warning|error" "$OUT/build.log" >&2
  die "build produced warnings/errors"
fi
echo "compiled_objects=$(grep -cE '^CC ' "$OUT/build.log")" >> "$OUT/build_record.txt"

echo "-- effective values (compiler preprocessor, dump_macros.sh)"
"$FORMAL_SCRIPTS/dump_macros.sh" > "$OUT/macro_dump.txt" 2>&1
: > "$OUT/macro_check.txt"
fail=0
chk() { # chk <macro> <want>
  local got; got="$(grep -oP "^#define $1 \K.*" "$OUT/macro_dump.txt" | head -1 || true)"
  echo "$1=$got (want $2)" | tee -a "$OUT/macro_check.txt"
  [ "$got" = "$2" ] || { echo "FATAL: effective $1='$got' != '$2'" >&2; fail=1; }
}
chk RT_LWIP_TCP_SND_BUF "$QP_SND_BUF"
chk RT_LWIP_TCP_SND_QUEUELEN "$QP_QUEUELEN"
chk RT_LWIP_TCP_SEG_NUM "$QP_SEG"
chk RT_LWIP_TCP_WND "$QP_WND"
chk TCP_MSS "$QP_MSS"
chk TFG_QPILOT_DIAG 1
chk TFG_QPILOT_IMAGE "\"$ID\""
chk TFG_QPILOT_WRITE_BYTES "$QP_WRITE"
chk INSTR_APP_WRITE_BYTES "${QP_WRITE}u"
chk LWIP_TCPIP_CORE_LOCKING 1
chk LWIP_NETIF_TX_SINGLE_PBUF 0
chk LWIP_WND_SCALE 0
if grep -qE "^#define LWIP_DISABLE_TCP_SANITY_CHECKS" "$OUT/macro_dump.txt"; then
  chk LWIP_DISABLE_TCP_SANITY_CHECKS 0
else
  echo "LWIP_DISABLE_TCP_SANITY_CHECKS=<undefined in tcp_out.c TU; init.c defaults it to 0>" | tee -a "$OUT/macro_check.txt"
fi
# sanity rule arithmetic, recorded explicitly (init.c:301-317)
python3 - "$QP_SND_BUF" "$QP_QUEUELEN" "$QP_SEG" "$QP_MSS" <<'PY' | tee -a "$OUT/macro_check.txt"
import sys
b, q, s, m = map(int, sys.argv[1:])
lo = b // 2; qlo = q // 2
rules = [
  ("MEMP_NUM_TCP_SEG >= TCP_SND_QUEUELEN", s >= q),
  ("TCP_SND_BUF >= 2*TCP_MSS", b >= 2 * m),
  ("TCP_SND_QUEUELEN >= 2*(TCP_SND_BUF/TCP_MSS) = %d" % (2 * (b // m)), q >= 2 * (b // m)),
  ("TCP_SNDLOWAT(%d) < TCP_SND_BUF" % lo, lo < b),
  ("TCP_SNDLOWAT < 0xFFFF-4*MSS", lo < 0xFFFF - 4 * m),
  ("TCP_SNDQUEUELOWAT(%d) < TCP_SND_QUEUELEN" % qlo, qlo < q),
]
for name, ok in rules:
    print("sanity: %-55s %s" % (name, "OK" if ok else "VIOLATED"))
if not all(ok for _, ok in rules):
    sys.exit(1)
PY
[ "$fail" -eq 0 ] || exit 1

echo "-- link checks"
IPERF_COUNT="$(arm-none-eabi-nm rtthread.elf | grep -c '^[0-9a-f]* T iperf$' || true)"
QPD_SYMS="$(arm-none-eabi-nm rtthread.elf | grep -c ' T qpd_' || true)"
QDIAG_CMDS="$(arm-none-eabi-nm rtthread.elf | grep -cE '__fsym_qdiag_(dump|trace|cfg|selftest)$' || true)"
HOOKS_IN_LWIP="$(arm-none-eabi-nm build/kernel/components/net/lwip/lwip-2.0.3/src/core/tcp_out.o build/kernel/components/net/lwip/lwip-2.0.3/src/api/api_msg.o | grep -c ' U qpd_' || true)"
HOOKS_IN_INSTR="$(arm-none-eabi-nm build/applications/instr.o | grep -c ' U qpd_' || true)"
NODELAY_IN_IPERF="$(arm-none-eabi-nm build/packages/netutils-latest/iperf/iperf.o | grep -c ' U qpd_note_nodelay' || true)"
{
  echo "nm_iperf_T_count=$IPERF_COUNT"
  echo "nm_qpd_T_symbols=$QPD_SYMS"
  echo "nm_qdiag_msh_cmds=$QDIAG_CMDS"
  echo "nm_lwip_undef_qpd_refs(tcp_out.o+api_msg.o)=$HOOKS_IN_LWIP"
  echo "nm_instr_undef_qpd_refs=$HOOKS_IN_INSTR"
  echo "nm_iperf_qpd_note_nodelay_ref=$NODELAY_IN_IPERF"
} | tee "$OUT/nm_check.txt"
[ "$IPERF_COUNT" = "1" ]   || die "expected exactly 1 linked iperf symbol, found $IPERF_COUNT"
[ "$QPD_SYMS" = "18" ]      || die "expected 18 global qpd_ functions linked, found $QPD_SYMS"
[ "$QDIAG_CMDS" = "4" ]    || die "expected 4 qdiag msh commands, found $QDIAG_CMDS"
[ "$HOOKS_IN_LWIP" = "13" ] || die "expected 13 distinct qpd_ hook references in tcp_out.o+api_msg.o, found $HOOKS_IN_LWIP"
[ "$HOOKS_IN_INSTR" = "4" ] || die "expected 4 qpd_ sampler references in instr.o, found $HOOKS_IN_INSTR"
[ "$NODELAY_IN_IPERF" = "1" ] || die "iperf.o does not reference qpd_note_nodelay"

arm-none-eabi-size rtthread.elf | tee "$OUT/size.txt"
cp rtthread.elf "$QP_IMG/$ID.elf"
{
  echo "rtthread_elf_sha256=$(sha rtthread.elf)"
  echo "rtthread_bin_sha256=$(sha rtthread.bin)"
  echo "archived_elf=$QP_IMG/$ID.elf"
  echo "archived_elf_sha256=$(sha "$QP_IMG/$ID.elf")"
} | tee "$OUT/sha256.txt"
echo "build_ok_utc=$(utc)" >> "$OUT/build_record.txt"
echo "== OK: image $ID built and verified; restoring tree =="
