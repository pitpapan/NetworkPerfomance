#!/bin/bash
# Classify and record ONE alpha-1 attempt directory with the formal collector.
# Usage: record_formal.sh <attempt_dir> [results_csv]
#   results_csv defaults to the dataset's collector rows (formal_lib.sh
#   FX_RESULTS: experiment/results.csv for the archived formal_alpha dataset)
#   for kind=formal and to FX_READINESS_RESULTS for kind=readiness (readiness
#   attempts never enter the formal results). The attempt is classified under
#   the protocol version written in its own meta.txt (alpha-1 for the archived
#   campaign, alpha-1.1 for attempts run after section 9 of alpha_protocol.md).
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
  formal) DEF="$FX_RESULTS" ;;
  readiness) DEF="$FX_READINESS_RESULTS" ;;
  *) die "unknown kind '$KIND'" ;;
esac
RES="${2:-$DEF}"
export COLLECT_RESULTS_DIR="${COLLECT_RESULTS_DIR:-$FX_MARKERS}"
# The attempt's own version decides the gates. Anything but the archived
# alpha-1 is judged as alpha-1.1, so a missing or unknown version still runs
# the alpha gates, which then record it as INVALID (fail closed, never legacy).
PV="$(m protocol_version || true)"
[ "$PV" = "alpha-1" ] || PV="alpha-1.1"
NOTES="kind=$KIND;slot=$(m slot_id);attempt=$(m attempt_number);outcome=$(m outcome);stop_met_last=$(m stop_met_last)"
"$FX_SCRIPT_DIR/collect_run_meta.sh" \
  --protocol-version "$PV" --attempt-dir "$ADIR" --results-csv "$RES" \
  --run-id "$(m run_id)" --config "$(m config)" --rtt-target "$(m delay_ms)" --rep "$(m rep)" \
  --set "$(m set)" \
  --instr-json "$ADIR/instr_dump.json" --trace "$ADIR/instr.trace" \
  --host-csv "$ADIR/host_iperf.csv" --boot-banner "$ADIR/boot_banner.txt" \
  --notes "$NOTES"
