#!/bin/bash
# Build the alpha-1 formal firmware images once, before the campaign, and
# archive their identity. Usage: build_formal_images.sh <L0|L1|L2|STOCK> [...]
#
# Differs from set_config.sh in where evidence goes: set_config.sh writes
# fixed paths (raw_logs/build_<CFG>.log, macro_dump_<CFG>.txt) that already
# hold Phase 0 evidence and would be overwritten. This script writes
# docs/tfg_evidence/raw_logs/formal_alpha/builds/<ID>/ and refuses to replace
# an existing record. It
#   1. refuses to run while QEMU runs, while scons runs, or while
#      rtconfig.h/.config differ from HEAD (never clobbers other work);
#   2. requires the formal iperf.c (experiment/deps/check_deps.sh);
#   3. sets RT_LWIP_TCP_SND_BUF/SND_QUEUELEN/SEG_NUM/WND in BOTH rtconfig.h and
#      .config (no other edit), builds with scons -j2, fails on any
#      warning/error;
#   4. verifies effective values with the compiler preprocessor
#      (dump_macros.sh), the lwIP sanity-rule arithmetic, iperf linked once and
#      the instr hooks linked;
#   5. copies the ELF to experiment/images/<ID>.elf (gitignored) and records
#      sha256 of the ELF, iperf.c and sd.bin;
#   6. ALWAYS restores rtconfig.h/.config to HEAD afterwards.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/formal_lib.sh"

[ "$#" -ge 1 ] || die "Usage: build_formal_images.sh <L0|L1|L2|STOCK> [...]"
[ "$FX_CLOSED" = 1 ] && die "dataset formal_alpha is closed (archived alpha-1 builds); set FX_DATASET=<new name> to build images for a new dataset"
cd "$BSP_DIR"
no_measurement_running
pgrep -x scons >/dev/null 2>&1 && die "another scons is running"
git -C "$RTT_ROOT" diff --quiet HEAD -- bsp/qemu-vexpress-a9/rtconfig.h bsp/qemu-vexpress-a9/.config \
  || die "rtconfig.h/.config differ from HEAD; refusing to edit them"
"$EXP_DIR/deps/check_deps.sh"

TMP="$(mktemp -d)"
cp rtconfig.h "$TMP/rtconfig.h"; cp .config "$TMP/dot.config"
restore() {
  local rc=$?
  cp "$TMP/rtconfig.h" rtconfig.h; cp "$TMP/dot.config" .config; rm -rf "$TMP"
  git -C "$RTT_ROOT" diff --quiet HEAD -- bsp/qemu-vexpress-a9/rtconfig.h bsp/qemu-vexpress-a9/.config \
    || { echo "FATAL: rtconfig.h/.config do not match HEAD after restore" >&2; rc=1; }
  exit $rc
}
trap restore EXIT

WND=2048
MSS=1460
mkdir -p "$FX_IMG" "$FX_BUILDS"

for ID in "$@"; do
  case "$ID" in L0|L1|L2|STOCK) ;; *) die "image id must be L0|L1|L2|STOCK (PINNED uses L0)";; esac
  read -r SND_BUF QUEUELEN SEG <<<"$(config_params "$ID")"
  OUT="$FX_BUILDS/$ID"
  [ -e "$OUT" ] && die "build record $OUT already exists; refusing to replace it"
  mkdir -p "$OUT"
  echo "== build $ID: SND_BUF=$SND_BUF QUEUELEN=$QUEUELEN SEG=$SEG WND=$WND =="
  {
    echo "image=$ID tcp_snd_buf=$SND_BUF tcp_snd_queuelen=$QUEUELEN memp_num_tcp_seg=$SEG tcp_wnd=$WND"
    echo "protocol_version=$PROTOCOL_VERSION"
    echo "built_utc=$(utc)"
    echo "git_head=$(git -C "$RTT_ROOT" rev-parse HEAD)"
    echo "git_branch=$(git -C "$RTT_ROOT" branch --show-current)"
    echo "git_status_short_begin"; git -C "$RTT_ROOT" status --short --untracked-files=no; echo "git_status_short_end"
    echo "iperf_c_sha256=$(sha "$BSP_DIR/packages/netutils-latest/iperf/iperf.c")"
    echo "toolchain=$(arm-none-eabi-gcc --version | head -1)"
  } > "$OUT/build_record.txt"

  cp "$TMP/rtconfig.h" rtconfig.h; cp "$TMP/dot.config" .config
  sed -i -E "s/^#define RT_LWIP_TCP_SND_BUF [0-9]+/#define RT_LWIP_TCP_SND_BUF $SND_BUF/" rtconfig.h
  sed -i -E "s/^#define RT_LWIP_TCP_SND_QUEUELEN [0-9]+/#define RT_LWIP_TCP_SND_QUEUELEN $QUEUELEN/" rtconfig.h
  sed -i -E "s/^#define RT_LWIP_TCP_SEG_NUM [0-9]+/#define RT_LWIP_TCP_SEG_NUM $SEG/" rtconfig.h
  sed -i -E "s/^#define RT_LWIP_TCP_WND [0-9]+/#define RT_LWIP_TCP_WND $WND/" rtconfig.h
  sed -i -E "s/^CONFIG_RT_LWIP_TCP_SND_BUF=[0-9]+/CONFIG_RT_LWIP_TCP_SND_BUF=$SND_BUF/" .config
  sed -i -E "s/^CONFIG_RT_LWIP_TCP_SND_QUEUELEN=[0-9]+/CONFIG_RT_LWIP_TCP_SND_QUEUELEN=$QUEUELEN/" .config
  sed -i -E "s/^CONFIG_RT_LWIP_TCP_SEG_NUM=[0-9]+/CONFIG_RT_LWIP_TCP_SEG_NUM=$SEG/" .config
  sed -i -E "s/^CONFIG_RT_LWIP_TCP_WND=[0-9]+/CONFIG_RT_LWIP_TCP_WND=$WND/" .config
  for pair in "RT_LWIP_TCP_SND_BUF:$SND_BUF" "RT_LWIP_TCP_SND_QUEUELEN:$QUEUELEN" \
              "RT_LWIP_TCP_SEG_NUM:$SEG" "RT_LWIP_TCP_WND:$WND"; do
    m="${pair%%:*}"; want="${pair##*:}"
    h="$(grep -oP "^#define $m \K[0-9]+" rtconfig.h || true)"
    c="$(grep -oP "^CONFIG_$m=\K[0-9]+" .config || true)"
    { [ "$h" = "$want" ] && [ "$c" = "$want" ]; } || die "$m drift: rtconfig.h=$h .config=$c want=$want"
  done
  git -C "$RTT_ROOT" diff --no-color -- bsp/qemu-vexpress-a9/rtconfig.h > "$OUT/rtconfig_h.diff"
  git -C "$RTT_ROOT" diff --no-color -- bsp/qemu-vexpress-a9/.config > "$OUT/dot_config.diff"

  set +e
  scons -j2 > "$OUT/build.log" 2>&1
  RC=$?
  set -e
  [ "$RC" -eq 0 ] || die "scons failed (rc=$RC), see $OUT/build.log"
  if grep -qiE "warning|error" "$OUT/build.log"; then
    grep -iE "warning|error" "$OUT/build.log" >&2
    die "build produced warnings/errors ($OUT/build.log)"
  fi

  "$FX_SCRIPT_DIR/dump_macros.sh" > "$OUT/macro_dump.txt" 2>&1
  : > "$OUT/macro_check.txt"
  fail=0
  chk() {
    local got; got="$(grep -oP "^#define $1 \K.*" "$OUT/macro_dump.txt" | head -1 || true)"
    echo "$1=$got (want $2)" >> "$OUT/macro_check.txt"
    [ "$got" = "$2" ] || { echo "FATAL: effective $1='$got' != '$2'" >&2; fail=1; }
  }
  chk RT_LWIP_TCP_SND_BUF "$SND_BUF"
  chk RT_LWIP_TCP_SND_QUEUELEN "$QUEUELEN"
  chk RT_LWIP_TCP_SEG_NUM "$SEG"
  chk RT_LWIP_TCP_WND "$WND"
  chk TCP_MSS "$MSS"
  chk LWIP_WND_SCALE 0
  chk LWIP_TCPIP_CORE_LOCKING 1
  if grep -q "^#define TFG_QPILOT" "$OUT/macro_dump.txt"; then
    echo "FATAL: exploratory TFG_QPILOT macros present in a formal build" >&2; fail=1
  fi
  [ "$fail" -eq 0 ] || die "effective-value check failed ($OUT/macro_check.txt)"
  python3 - "$SND_BUF" "$QUEUELEN" "$SEG" "$MSS" <<'PY' >> "$OUT/macro_check.txt"
import sys
b, q, s, m = map(int, sys.argv[1:])
rules = [("MEMP_NUM_TCP_SEG >= TCP_SND_QUEUELEN", s >= q),
         ("TCP_SND_BUF >= 2*TCP_MSS", b >= 2 * m),
         ("TCP_SND_QUEUELEN >= 2*(TCP_SND_BUF/TCP_MSS) = %d" % (2 * (b // m)), q >= 2 * (b // m)),
         ("TCP_SND_BUF <= 0xFFFF (u16 snd_buf)", b <= 0xFFFF)]
for name, ok in rules:
    print("sanity: %-50s %s" % (name, "OK" if ok else "VIOLATED"))
sys.exit(0 if all(ok for _, ok in rules) else 1)
PY
  IPERF_COUNT="$(arm-none-eabi-nm rtthread.elf | grep -c '^[0-9a-f]* T iperf$' || true)"
  INSTR_ATTACH="$(arm-none-eabi-nm rtthread.elf | grep -c ' T instr_attach_client_socket$' || true)"
  IPERF_REFS="$(arm-none-eabi-nm build/packages/netutils-latest/iperf/iperf.o | grep -cE ' U instr_(attach|detach)_client_socket$' || true)"
  QPD="$(arm-none-eabi-nm rtthread.elf | grep -c ' qpd_' || true)"
  {
    echo "nm_iperf_T_count=$IPERF_COUNT"
    echo "nm_instr_attach_T=$INSTR_ATTACH"
    echo "nm_iperf_o_instr_refs=$IPERF_REFS"
    echo "nm_qpd_symbols=$QPD"
  } > "$OUT/nm_check.txt"
  [ "$IPERF_COUNT" = "1" ] || die "expected 1 linked iperf symbol, found $IPERF_COUNT"
  [ "$INSTR_ATTACH" = "1" ] || die "instr_attach_client_socket not linked"
  [ "$IPERF_REFS" = "2" ] || die "iperf.o does not reference both instr hooks ($IPERF_REFS)"
  [ "$QPD" = "0" ] || die "exploratory qpd_ symbols present ($QPD)"
  arm-none-eabi-size rtthread.elf > "$OUT/size.txt"
  [ -e "$FX_IMG/$ID.elf" ] && die "$FX_IMG/$ID.elf already exists; refusing to replace it"
  cp rtthread.elf "$FX_IMG/$ID.elf"
  {
    echo "archived_elf=experiment/images/$ID.elf"
    echo "archived_elf_sha256=$(sha "$FX_IMG/$ID.elf")"
    echo "rtthread_bin_sha256=$(sha rtthread.bin)"
    echo "sd_bin_sha256=$(sha sd.bin)"
  } > "$OUT/sha256.txt"
  echo "build_ok_utc=$(utc)" >> "$OUT/build_record.txt"
  cat "$OUT/sha256.txt"
done
echo "== OK: built $*; restoring rtconfig.h/.config =="
