#!/bin/bash
# Bounded verification of the alpha-1 measurement path (CLAUDE_TFG_ALPHA_PLAN.md
# Stage 3). Fixtures are the two real readiness attempts
# (raw_logs/formal_alpha/attempts/ready_L2_{000,500}_1), copied to a temporary
# directory and mutated there; no archived file and no real results file is
# touched (results go to a temp CSV, completion markers to a temp dir).
#   1. N19: short-but-internally-complete trace fails, a qualifying one passes,
#      a truncated trace still fails completeness, the 59.0 s boundary is exact.
#   2. host window: direct byte/time arithmetic incl. zero rows; missing or
#      misleading rows cannot pass (host_window.py selftest + real-file check).
#   3. the real collector keeps a compliant collapse VALID_ANOMALOUS, protocol
#      failures INVALID; archived pilot evidence reproduces unchanged.
#   4. identity/artefacts/resume: run_id mismatch, second connection, missing
#      artefact, duplicate recording, reused run_id, --force, ledger states,
#      closed formal_alpha dataset (runner and driver refuse new attempts).
#  4b. alpha-1.1 guest/host connection cross-check (alpha_protocol.md section 9):
#      matching port passes, mismatching port / missing listing / two guest
#      connections are INVALID, archived alpha-1 attempts are not affected.
set -uo pipefail
# The fixtures, the closed-dataset checks and the registered image hashes all
# belong to the archived alpha-1 dataset. Pin it, so an FX_DATASET exported for
# a new dataset can never turn these checks into live attempts (Beta review).
export FX_DATASET=formal_alpha
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
S="$(cd "$HERE/.." && pwd)"
ROOT="$(cd "$S/../../../.." && pwd)"
A="$ROOT/docs/tfg_evidence/raw_logs/formal_alpha/attempts"
PILOT="$ROOT/docs/tfg_evidence/raw_logs/pilot_20ms"
T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT
export COLLECT_RESULTS_DIR="$T/markers"
RES="$T/results.csv"
PASS=0; FAIL=0
ok()  { echo "OK    $*"; PASS=$((PASS + 1)); }
bad() { echo "FAIL  $*"; FAIL=$((FAIL + 1)); }
expect() { # expect <name> <cond-cmd...>
  local n="$1"; shift
  if "$@"; then ok "$n"; else bad "$n"; fi
}
fx() { rm -rf "$T/$2"; cp -r "$A/$1" "$T/$2"; echo "$T/$2"; }
gates() { python3 "$S/alpha_gates.py" "$1"; }
reasons() { gates "$1" | python3 -c 'import json,sys; print("\n".join(json.load(sys.stdin)["invalid_reasons"]))'; }
record() { # record <dir> -> prints validity_class of the row it wrote
  "$S/record_formal.sh" "$1" "$RES" > "$1.record.log" 2>&1
  python3 - "$RES" "$(grep -oP '^run_id=\K.*' "$1/meta.txt" | tail -1)" <<'PY'
import csv, sys
rows = [r for r in csv.DictReader(open(sys.argv[1])) if r["run_id"] == sys.argv[2]]
print(rows[-1]["validity_class"] + "|" + rows[-1]["invalid_reason"] if rows else "NO_ROW|")
PY
}
rid() { sed -i "s/^run_id=.*/run_id=$2/" "$1/meta.txt"; python3 - "$1" "$2" <<'PY'
import json, os, sys, re
d, new = sys.argv[1], sys.argv[2]
for f in ("instr_dump.json", "instr_dump_after.json"):
    j = json.load(open(os.path.join(d, f))); j["run_id"] = new; open(os.path.join(d, f), "w").write(json.dumps(j) + "\n")
t = open(os.path.join(d, "instr.trace")).read()
t = re.sub(r"run_id=\S+", "run_id=" + new, t); open(os.path.join(d, "instr.trace"), "w").write(t)
PY
}

echo "== 1. N19 coverage =="
Q="$(fx ready_L2_500_1 q500)"
expect "qualifying real trace has no N19 reason" bash -c "! (python3 '$S/alpha_gates.py' '$Q' | grep -q 'N19 coverage')"
SH="$(fx ready_L2_500_1 short10)"; rid "$SH" t_short10
python3 - "$SH" <<'PY'
# internally complete 10-s trace: keep the first 500 samples and make the dump
# agree with them exactly (count, last tick, span, mech counts)
import json, os, sys
d = sys.argv[1]
lines = open(os.path.join(d, "instr.trace")).read().split("\n")
hdr, rows = lines[:2], [l for l in lines[2:] if l[:1].isdigit()][:500]
end = [l for l in lines if l.startswith("INSTR_TRACE_END")][0]
hdr[0] = hdr[0].replace("written=", "written_was=")
open(os.path.join(d, "instr.trace"), "w").write("\n".join(hdr + rows + [end]) + "\n")
j = json.load(open(os.path.join(d, "instr_dump.json")))
ticks = [int(r.split(",")[1]) for r in rows]
sb = [int(r.split(",")[2]) for r in rows]; un = [int(r.split(",")[6]) for r in rows]
j["sample_count"] = len(rows); j["trace_written"] = len(rows)
j["last_sample_tick"] = ticks[-1]; j["sample_span_ticks"] = ticks[-1] - ticks[0]
j["mech_app_limited"] = sum(1 for x in sb if x > 0)
j["mech_unsent_pending"] = sum(1 for x, u in zip(sb, un) if x == 0 and u > 0)
j["mech_ack_pending"] = len(rows) - j["mech_app_limited"] - j["mech_unsent_pending"]
open(os.path.join(d, "instr_dump.json"), "w").write(json.dumps(j) + "\n")
ja = json.load(open(os.path.join(d, "instr_dump_after.json"))); ja["sample_count"] = len(rows)
open(os.path.join(d, "instr_dump_after.json"), "w").write(json.dumps(ja) + "\n")
PY
R="$(record "$SH")"
expect "short internally-complete trace -> INVALID with N19 reason" bash -c "[[ '$R' == INVALID* && '$R' == *'N19 coverage: guest span 9.98 s'* ]]"
expect "short trace is not reported as incomplete (case C, not D)" bash -c "[[ '$R' != *'trace incomplete'* ]]"
TR="$(fx ready_L2_500_1 trunc)"; rid "$TR" t_trunc
python3 - "$TR" <<'PY'
import os, sys
d = sys.argv[1]; p = os.path.join(d, "instr.trace")
L = open(p).read().split("\n"); data = [i for i, l in enumerate(L) if l[:1].isdigit()]
drop = set(data[-100:]); open(p, "w").write("\n".join(l for i, l in enumerate(L) if i not in drop))
PY
R="$(record "$TR")"
expect "truncated trace -> INVALID (trace incomplete)" bash -c "[[ '$R' == INVALID* && '$R' == *'trace incomplete'* ]]"
B="$(fx ready_L2_500_1 bound)"
for span in 5900 5899; do
  python3 - "$B" "$span" <<'PY'
import json, os, sys
p = os.path.join(sys.argv[1], "instr_dump.json"); j = json.load(open(p)); j["sample_span_ticks"] = int(sys.argv[2])
open(p, "w").write(json.dumps(j) + "\n")
PY
  if [ "$span" = 5900 ]; then
    expect "span 5900 ticks @100 Hz = 59.00 s passes the floor" bash -c "! (python3 '$S/alpha_gates.py' '$B' | grep -q 'N19 coverage')"
  else
    expect "span 5899 ticks @100 Hz = 58.99 s fails the floor" bash -c "python3 '$S/alpha_gates.py' '$B' | grep -q 'N19 coverage: guest span 58.99 s'"
  fi
done

echo "== 2. host [3,60) window =="
python3 "$S/host_window.py" selftest > "$T/hw.log" 2>&1
expect "host_window selftest (zero rows, missing row, partial last row, 2nd conn, orphan)" grep -q "HOST_WINDOW_SELFTEST PASS" "$T/hw.log"
W="$(awk -F, 'NF>=9 { split($7,t,"-"); if (t[2]-t[1]<=1.6 && t[1]>=3 && t[1]<60) s+=$8 } NF==6 { split($4,t,"-"); if (t[1]>=3 && t[1]<60) s+=$5 } END {print s}' "$A/ready_L2_000_1/host_iperf.csv")"
G="$(python3 "$S/host_window.py" "$A/ready_L2_000_1/host_iperf.csv" | python3 -c 'import json,sys; w=json.load(sys.stdin)["window"]; print(w["bytes"], w["rows"])')"
expect "real 0-ms capture: window bytes equal independent awk sum ($W), 57 rows" bash -c "[ '$G' = '$W 57' ]"

echo "== 3. collector classification =="
C="$(fx ready_L2_000_1 collapse)"; rid "$C" t_collapse
R="$(record "$C")"
expect "real compliant collapse (N8 flag only) -> VALID_ANOMALOUS" bash -c "[[ '$R' == VALID_ANOMALOUS* ]]"
N="$(fx ready_L2_500_1 normal)"; rid "$N" t_normal
R="$(record "$N")"
expect "real compliant 500-ms attempt -> VALID_NORMAL" bash -c "[[ '$R' == 'VALID_NORMAL|' ]]"
D="$(fx ready_L2_500_1 drop)"; rid "$D" t_drop
sed -i 's/(dropped 0,/(dropped 1,/' "$D/qdisc_post.txt"
R="$(record "$D")"
expect "qdisc drop delta 1 -> INVALID" bash -c "[[ '$R' == INVALID* && '$R' == *'qdisc dropped delta=1'* ]]"
I="$(fx ready_L2_500_1 img)"; rid "$I" t_img
sed -i 's/^image_sha256=.*/image_sha256=0000/' "$I/meta.txt"
R="$(record "$I")"
expect "wrong booted image -> INVALID" bash -c "[[ '$R' == INVALID* && '$R' == *'booted image sha256 0000'* ]]"
Wd="$(fx ready_L2_500_1 wd)"; rid "$Wd" t_wd
sed -i 's/^duration_reached=1/duration_reached=0/; s/^outcome=COMPLETED/outcome=FAILED_DURING_MEASUREMENT/' "$Wd/meta.txt"
R="$(record "$Wd")"
expect "watchdog expiry -> INVALID (stop rule + harness)" bash -c "[[ '$R' == INVALID* && '$R' == *'duration_reached=0'* ]]"
Z="$(fx ready_L2_000_1 netem0)"; rid "$Z" t_netem0
sed -i 's/^qdisc fq_codel 0: root/qdisc netem 8009: root refcnt 2 limit 1000 delay 0ms/' "$Z/qdisc_pre.txt"
R="$(record "$Z")"
r_has() { [[ "$R" == "$1"* && "$R" == *"$2"* ]]; }   # quote-safe: reason texts may contain quotes
expect "0-ms attempt with a netem root before the transfer -> INVALID" r_has INVALID "wrong netem representation before"
CDW="$S/compute_discard_windowed_mechfrac.py" python3 - "$PILOT" > "$T/pilot.txt" 2>&1 <<'PY'
import json, os, re, subprocess, sys, statistics
P = sys.argv[1]; out = {}
for f in sorted(os.listdir(P)):
    m = re.match(r"(pilot20_(L\d)_r(\d+)_\d+)\.json$", f)
    if not m: continue
    rid, lvl, rtt = m.groups()
    r = subprocess.run([sys.executable, os.environ["CDW"], os.path.join(P, f), os.path.join(P, rid + ".trace")],
                       capture_output=True, text=True)
    out.setdefault("%s/%s" % (lvl, rtt), []).append(json.loads(r.stdout)["windowed"]["fraction_pct"]["app_limited"])
for k in sorted(out): print("%s %d %.3f" % (k, len(out[k]), statistics.mean(out[k])))
PY
expect "archived 20-ms pilot reproduces 13's published means (3.310/1.137/3.989/0.316)" \
  bash -c "[ \"\$(tr '\n' ' ' < '$T/pilot.txt')\" = 'L0/50 6 3.310 L1/50 6 1.137 L2/50 6 3.989 L2/500 6 0.316 ' ]"
expect "no archived raw file modified" bash -c "git -C '$ROOT' diff --quiet HEAD -- docs/tfg_evidence/raw_logs/pilot_20ms docs/tfg_evidence/raw_logs/b1_capture"

echo "== 4. identity, artefacts, resume =="
M="$(fx ready_L2_500_1 mism)"; rid "$M" t_mism
python3 - "$M" <<'PY'
import json, os, sys
p = os.path.join(sys.argv[1], "instr_dump.json"); j = json.load(open(p)); j["run_id"] = "someone_else"
open(p, "w").write(json.dumps(j) + "\n")
PY
R="$(record "$M")"
expect "instr_dump from another run -> INVALID (run_id mismatch)" bash -c "[[ '$R' == INVALID* && '$R' == *'run_id mismatch'* ]]"
K="$(fx ready_L2_500_1 conn2)"; rid "$K" t_conn2
echo "20261130170000,192.168.10.2,49200,192.168.10.1,5001,7,0.0-1.0,1000,8000" >> "$K/host_iperf.csv"
R="$(record "$K")"
expect "second connection in the capture -> INVALID (identity)" bash -c "[[ '$R' == INVALID* && '$R' == *'expected exactly one connection'* ]]"
X="$(fx ready_L2_500_1 miss)"; rid "$X" t_miss
rm "$X/hostmon.csv" "$X/boot_banner.txt"
R="$(record "$X")"
expect "missing artefacts -> INVALID row (not a silent skip)" bash -c "[[ '$R' == INVALID* && '$R' == *'required artefact missing: boot_banner.txt, hostmon.csv'* ]]"
N2="$(wc -l < "$RES")"
"$S/record_formal.sh" "$N" "$RES" > "$T/dup.log" 2>&1; RC=$?
expect "re-recording a recorded run_id is refused, no row added" bash -c "[ $RC -ne 0 ] && [ \"\$(wc -l < '$RES')\" = '$N2' ] && grep -q 'already COMPLETE' '$T/dup.log'"
"$S/collect_run_meta.sh" --protocol-version alpha-1 --force --run-id x --config L2 --rtt-target 500 --rep 0 \
  --attempt-dir "$N" --boot-banner a --instr-json a --trace a --host-csv a --results-csv "$RES" > "$T/force.log" 2>&1; RC=$?
expect "--force refused under alpha-1" bash -c "[ $RC -ne 0 ] && grep -q 'not allowed' '$T/force.log'"
"$S/run_formal.sh" ready_L2_500_1 L2 500 readiness > "$T/reuse.log" 2>&1; RC=$?
expect "run_formal refuses an existing run_id (before any action)" bash -c "[ $RC -ne 0 ] && grep -q 'already used' '$T/reuse.log'"
"$S/run_formal.sh" t_closed_ds L2 500 readiness > "$T/closed.log" 2>&1; RC=$?
expect "run_formal refuses a new attempt in the closed formal_alpha dataset (nothing created)" \
  bash -c "[ $RC -ne 0 ] && grep -q 'is closed' '$T/closed.log' && [ ! -e '$A/t_closed_ds' ]"
python3 "$S/run_formal_campaign.py" --rounds 1 > "$T/campclosed.log" 2>&1; RC=$?
expect "campaign driver refuses to launch in the closed formal_alpha dataset" \
  bash -c "[ $RC -eq 2 ] && grep -q 'is closed' '$T/campclosed.log'"

echo "== 4b. alpha-1.1 guest/host connection cross-check (section 9) =="
netstat_block() { # netstat_block <dir> <local_port> [<second_local_port>]
  printf 'msh />netstat\r\r\nActive PCB states:\r\r\nListen PCB states:\r\r\nTIME-WAIT PCB states:\r\r\n' >> "$1/console.log"
  for p in "${@:2}"; do
    printf '#0 192.168.10.2:%s <==> 192.168.10.1:5001 snd_nxt 0x0003C001 rcv_nxt 0x00000001 state: TIME_WAIT\r\r\n' "$p" >> "$1/console.log"
  done
  printf 'Active UDP PCB states:\r\r\nmsh />\r\n' >> "$1/console.log"
}
v11() { sed -i 's/^protocol_version=alpha-1$/protocol_version=alpha-1.1/' "$1/meta.txt"; }
G1="$(fx ready_L2_500_1 c11ok)"; rid "$G1" t_c11ok; v11 "$G1"; netstat_block "$G1" 49153
R="$(record "$G1")"
expect "alpha-1.1: guest TIME-WAIT PCB port = host client port -> VALID_NORMAL" bash -c "[[ '$R' == 'VALID_NORMAL|' ]]"
expect "alpha-1.1: match recorded in the collector notes" grep -q "guest_host_conn_check=match:49153:TIME_WAIT" "$RES"
G2="$(fx ready_L2_500_1 c11port)"; rid "$G2" t_c11port; v11 "$G2"; netstat_block "$G2" 49154
R="$(record "$G2")"
expect "alpha-1.1: guest port != host client port -> INVALID (identity)" r_has INVALID "connection identity (guest/host cross-check)"
G3="$(fx ready_L2_500_1 c11none)"; rid "$G3" t_c11none; v11 "$G3"
R="$(record "$G3")"
expect "alpha-1.1: no guest netstat listing -> INVALID (required output missing)" r_has INVALID "no guest netstat listing"
G4="$(fx ready_L2_500_1 c11two)"; rid "$G4" t_c11two; v11 "$G4"; netstat_block "$G4" 49153 49155
R="$(record "$G4")"
expect "alpha-1.1: two guest connections to the receiver -> INVALID" r_has INVALID "guest lists 2 connection(s)"
G5="$(fx ready_L2_500_1 c11nover)"; rid "$G5" t_c11nover; sed -i '/^protocol_version=/d' "$G5/meta.txt"
R="$(record "$G5")"
expect "attempt without a protocol version -> INVALID under the alpha gates (never legacy)" r_has INVALID "meta protocol_version=None"
expect "alpha-1 (archived) attempt: cross-check not recorded, no reason" bash -c \
  "python3 '$S/alpha_gates.py' '$A/ready_L2_500_1' | python3 -c 'import json,sys; j=json.load(sys.stdin); sys.exit(not (j[\"fields\"][\"guest_host_conn_check\"]==\"not_recorded_alpha-1\" and not j[\"invalid_reasons\"]))'"

python3 "$S/run_formal_campaign.py" selftest > "$T/camp.log" 2>&1
expect "ledger slot states: abort not counted, 1 invalid -> replacement, 2 -> exhausted, anomalous fills" grep -q "CAMPAIGN_SELFTEST PASS" "$T/camp.log"
python3 "$S/alpha_gates.py" selftest > "$T/ag.log" 2>&1
expect "netem representation (0 ms = default qdisc, no netem; jitter rejected)" grep -q "ALPHA_GATES_SELFTEST PASS" "$T/ag.log"
python3 "$S/parse_formal_console.py" selftest > "$T/pc.log" 2>&1
expect "console parser (CR/CR/LF, ANSI, interleaved line, run_id JSON)" grep -q "PARSE_SELFTEST PASS" "$T/pc.log"

echo "== $PASS passed, $FAIL failed =="
[ "$FAIL" -eq 0 ]
