#!/bin/bash
# Classify and record ONE alpha-1 attempt directory with the formal collector.
# Usage: record_formal.sh <attempt_dir> [results_csv]
#   results_csv defaults to experiment/results.csv for kind=formal and to
#   experiment/readiness_results.csv for kind=readiness (readiness attempts
#   never enter the formal results).
# Passes the attempt's own files to collect_run_meta.sh; a missing file is
# passed anyway so the collector records the attempt as INVALID with a named
# reason instead of silently skipping it. Refuses an attempt whose run never
# reached `iperf -c` (ABORTED_PREMEASUREMENT has no observation to record).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/formal_lib.sh"

ADIR="$(cd "${1:?Usage: record_formal.sh <attempt_dir> [results_csv]}" && pwd)"
META="$ADIR/meta.txt"
[ -f "$META" ] || die "no meta.txt in $ADIR"
m() { grep -oP "^$1=\K.*" "$META" | tail -1; }
[ "$(m measurement_started)" = "1" ] || die "$(m run_id): measurement never started (ABORTED_PREMEASUREMENT); nothing to record"
KIND="$(m kind)"
case "$KIND" in
  formal) DEF="$EXP_DIR/results.csv" ;;
  readiness) DEF="$EXP_DIR/readiness_results.csv" ;;
  *) die "unknown kind '$KIND'" ;;
esac
RES="${2:-$DEF}"
NOTES="kind=$KIND;slot=$(m slot_id);attempt=$(m attempt_number);outcome=$(m outcome);stop_met_last=$(m stop_met_last)"
"$FX_SCRIPT_DIR/collect_run_meta.sh" \
  --protocol-version "$PROTOCOL_VERSION" --attempt-dir "$ADIR" --results-csv "$RES" \
  --run-id "$(m run_id)" --config "$(m config)" --rtt-target "$(m delay_ms)" --rep "$(m rep)" \
  --set "$(m set)" \
  --instr-json "$ADIR/instr_dump.json" --trace "$ADIR/instr.trace" \
  --host-csv "$ADIR/host_iperf.csv" --boot-banner "$ADIR/boot_banner.txt" \
  --notes "$NOTES"
