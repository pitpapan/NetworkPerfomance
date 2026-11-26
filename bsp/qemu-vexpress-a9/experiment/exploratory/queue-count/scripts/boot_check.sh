#!/bin/bash
# Firmware-only check of one pilot image: boot it, capture the boot banners,
# run the synthetic diagnostic self-test and the msh read-backs, quit.
# Usage: boot_check.sh <A1|A2|A3|A4> [tap|user]
#
# Default netmode is "user" (QEMU user-mode networking, no privileges): the
# guest carries NO pilot traffic in this check, so it is not a measurement and
# produces no throughput number. It only shows that the image boots, reports
# the configuration it was built with, and that the diagnostic counters, reset
# and dump output agree with a scripted synthetic sequence (qdiag_selftest),
# re-verified host-side by parse_console.py.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/qp_lib.sh"

ID="${1:?Usage: boot_check.sh <A1|A2|A3|A4> [tap|user]}"
MODE="${2:-user}"
cell_params "$ID"
ELF="$QP_IMG/$ID.elf"
[ -f "$ELF" ] || die "missing image $ELF (run build_image.sh $ID)"
WANT_SHA="$(grep -oP '^archived_elf_sha256=\K\S+' "$QP_RAW/builds/$ID/sha256.txt")"
[ "$(sha "$ELF")" = "$WANT_SHA" ] || die "image $ELF does not match its build record"
no_measurement_running

OUT="$QP_RAW/boot_checks"
mkdir -p "$OUT"
LOGF="$OUT/${ID}_${MODE}_$(date -u +%Y%m%dT%H%M%SZ).console.log"
trap 'qemu_quit || true' EXIT

log "boot_check $ID ($MODE) -> $LOGF"
qemu_boot "$ELF" "$LOGF" "$MODE"
wait_log "$LOGF" 0 'msh />' 90 || die "no msh prompt within 90 s"
sleep 1
msh_expect "$LOGF" "qdiag_cfg" 'QPILOT_CFG image=' 10 || die "qdiag_cfg: no response"
msh_expect "$LOGF" "qdiag_selftest" 'QPD_SELFTEST_RESULT' 30 || die "qdiag_selftest: no result line"
msh_expect "$LOGF" "instr_tier" 'instr: tier=' 10 || die "instr_tier: no response"
msh_expect "$LOGF" "instr_interval" 'instr: interval=' 10 || die "instr_interval: no response"
msh_expect "$LOGF" "instr_reset bootcheck_$ID" "accumulators reset, run_id=bootcheck_$ID" 10 || die "instr_reset: no response"
msh_expect "$LOGF" "instr_dump" "\"run_id\":\"bootcheck_$ID\".*\\}" 10 || die "instr_dump: no response"
msh_expect "$LOGF" "qdiag_dump" "QPD_DUMP \\{\"run_id\":\"bootcheck_$ID\".*\\}" 10 || die "qdiag_dump: no response"
msh_expect "$LOGF" "qdiag_trace" "QPD_TRACE_END run_id=bootcheck_$ID" 10 || die "qdiag_trace: no response"
sleep 0.5
qemu_quit
trap - EXIT

python3 "$QP_SCRIPT_DIR/parse_console.py" bootcheck "$LOGF" --image "$ID" \
  --write-bytes "$QP_WRITE" --queuelen "$QP_QUEUELEN" --seg "$QP_SEG" --snd-buf "$QP_SND_BUF" \
  --wnd "$QP_WND" --run-id "bootcheck_$ID" | tee "${LOGF%.console.log}.check.txt"
