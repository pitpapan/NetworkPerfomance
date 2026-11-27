#!/bin/bash
# Test of the amendment-02 dual-clock stop condition (qp_lib.sh stop_conditions)
# on synthetic files and on the real smoke-run files. Writes only to a temp dir.
# Usage: test_stop_rule.sh   (exit 0 = all checks pass)
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/qp_lib.sh"

T="$(mktemp -d)"
FAILS=0
chk() { # chk <name> <want 0|1> <csv> <console> <offset>
  local out rc
  out="$(stop_conditions "$3" "$4" "$5")"; rc=$?
  if [ "$rc" = "$2" ]; then echo "OK   $1 rc=$rc ($out)"; else echo "FAIL $1 rc=$rc want=$2 ($out)"; FAILS=$((FAILS+1)); fi
}
csv() { # csv <file> <last_end_second>
  local f="$1" n="$2" s
  : > "$f"
  for s in $(seq 0 $((n - 1))); do
    echo "2026112700$(printf %04d "$s"),192.168.10.2,49153,192.168.10.1,5001,1,$s.0-$((s + 1)).0,13000,104000" >> "$f"
  done
}
con() { # con <file> <n_reports>
  local f="$1" n="$2" i
  printf 'msh />iperf -c 192.168.10.1 -p 5001\r\r\n' > "$f"
  for i in $(seq 1 "$n"); do printf '\033[32m[I/iperf] iperfc01: 0.1040 Mbps!\033[0m\r\r\n' >> "$f"; done
}

csv "$T/h60.csv" 60; csv "$T/h58.csv" 58; csv "$T/h63.csv" 63
con "$T/g11.log" 11; con "$T/g12.log" 12; con "$T/g13.log" 13
chk "host60_guest11_does_not_stop" 1 "$T/h60.csv" "$T/g11.log" 0
chk "host58_guest12_does_not_stop" 1 "$T/h58.csv" "$T/g12.log" 0
chk "host60_guest12_stops"         0 "$T/h60.csv" "$T/g12.log" 0
chk "host63_guest13_stops"         0 "$T/h63.csv" "$T/g13.log" 0
# reports printed before the offset (e.g. from an earlier connection) do not count
printf 'pre\r\r\n' > "$T/pre.log"; for i in $(seq 1 12); do printf '[I/iperf] iperfc01: 0.1 Mbps!\r\r\n' >> "$T/pre.log"; done
OFFPRE="$(stat -c %s "$T/pre.log")"; cat "$T/g11.log" >> "$T/pre.log"
chk "reports_before_offset_ignored" 1 "$T/h60.csv" "$T/pre.log" "$OFFPRE"
# summary row (interval > 1.6 s) must not count as reaching 60 s
csv "$T/h59s.csv" 59; echo "20261127009999,192.168.10.2,49153,192.168.10.1,5001,1,0.0-61.0,800000,104000" >> "$T/h59s.csv"
chk "summary_row_not_counted" 1 "$T/h59s.csv" "$T/g12.log" 0

# real smoke run: v1 stopped when the host reached 60 s; the guest had 11 reports
S="$QP_RAW/attempts/qpilot_smoke_A3"
if [ -d "$S" ]; then
  OFF="$(grep -abo 'msh />iperf -c' "$S/console.log" | head -1 | cut -d: -f1)"
  chk "smoke_run_would_not_have_stopped_under_A02" 1 "$S/host_iperf.csv" "$S/console.log" "$OFF"
fi
rm -rf "$T"
echo "STOP_RULE_TEST $([ "$FAILS" -eq 0 ] && echo PASS || echo FAIL)"
[ "$FAILS" -eq 0 ]
