#!/bin/bash
# Run ONE exploratory queue-count pilot attempt end to end and preserve every
# raw artefact. Usage: run_attempt.sh <run_id> <A1|A2|A3|A4> [attempt|smoke]
#
# Never overwrites: refuses if raw_logs/queue_count_pilot/attempts/<run_id>/
# already exists. Never retries. Never edits a raw file after writing it.
# The attempt "starts" when `iperf -c` is typed at the guest msh prompt
# (meta.txt measurement_started=1); a failure before that point is recorded
# as ABORTED_PREMEASUREMENT (protocol.md, "Attempt accounting").
#
# While the 60 s transfer runs, this script is the only thing the operator
# runs on the host; it polls two small files (console log, host CSV) at
# 0.3-0.5 s intervals and does nothing else.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/qp_lib.sh"

RID="${1:?Usage: run_attempt.sh <run_id> <A1|A2|A3|A4> [attempt|smoke]}"
ID="${2:?image id}"
KIND="${3:-attempt}"
[[ "$RID" =~ ^[A-Za-z0-9_]{1,31}$ ]] || die "run_id must be [A-Za-z0-9_]{1,31}"
[[ "$KIND" =~ ^(attempt|smoke)$ ]] || die "kind must be attempt|smoke"
cell_params "$ID"
ELF="$QP_IMG/$ID.elf"
OUT="$QP_RAW/attempts/$RID"
[ -e "$OUT" ] && die "run_id $RID already used ($OUT exists); allocate a new run_id"
mkdir -p "$OUT"
META="$OUT/meta.txt"
CON="$OUT/console.log"
CSV="$OUT/host_iperf.csv"
SRV_SESSION="qpilot_srv"
HMPID=""
note() { echo "$1=$2" >> "$META"; }

note run_id "$RID"; note kind "$KIND"; note image "$ID"; note write_bytes "$QP_WRITE"
note tcp_snd_queuelen "$QP_QUEUELEN"; note memp_num_tcp_seg "$QP_SEG"; note tcp_snd_buf "$QP_SND_BUF"
note tcp_wnd "$QP_WND"; note netem_delay_ms "$QP_DELAY_MS"; note sampling_interval_ms "$QP_INTERVAL_MS"
note run_duration_s "$QP_DURATION_S"; note discard_s "$QP_DISCARD_S"
note harness_git_head "$(git -C "$RTT_ROOT" rev-parse HEAD)"
note harness_git_dirty "$(git -C "$RTT_ROOT" status --porcelain --untracked-files=no | wc -l)"
note started_utc "$(utc)"
note measurement_started 0

finish() {
  local rc=$?
  set +e
  [ -n "$HMPID" ] && kill "$HMPID" 2>/dev/null
  tmux kill-session -t "$SRV_SESSION" 2>/dev/null
  qemu_quit >/dev/null 2>&1
  note ended_utc "$(utc)"
  note harness_exit_code "$rc"
  if [ "$rc" -ne 0 ]; then
    if grep -q '^measurement_started=1' "$META"; then note outcome FAILED_DURING_MEASUREMENT
    else note outcome ABORTED_PREMEASUREMENT; fi
  fi
  exit "$rc"
}
trap finish EXIT

log "== attempt $RID ($KIND) image=$ID write=$QP_WRITE QUEUELEN=$QP_QUEUELEN -> $OUT =="
[ "$(sha "$ELF")" = "$(grep -oP '^archived_elf_sha256=\K\S+' "$QP_RAW/builds/$ID/sha256.txt")" ] \
  || die "image $ELF does not match its build record"
note image_sha256 "$(sha "$ELF")"

"$QP_SCRIPT_DIR/preflight.sh" > "$OUT/preflight.log" 2>&1 || { tail -5 "$OUT/preflight.log"; die "preflight failed (see preflight.log)"; }

# ---- netem: only via the approved wrapper, verified after the change ----
{
  echo "before: $(tc qdisc show dev tap0 2>&1)"
  if ! verify_netem "$QP_DELAY_MS" >/dev/null; then
    echo "applying: sudo -n /usr/local/sbin/tfg-set-netem $QP_DELAY_MS"
    sudo -n /usr/local/sbin/tfg-set-netem "$QP_DELAY_MS"
  fi
  echo "verify:"; verify_netem "$QP_DELAY_MS"
} > "$OUT/netem_pre.log" 2>&1 || die "netem is not exactly 'delay ${QP_DELAY_MS}ms' (see netem_pre.log)"

# ---- boot ----
qemu_boot "$ELF" "$CON" tap
wait_log "$CON" 0 'msh />' 90 || die "no msh prompt within 90 s"
note qemu_pid "$(qemu_pid)"
note booted_utc "$(utc)"
sleep 1

ping -c 10 -i 0.5 -W 2 "$GUEST_IP" > "$OUT/ping_pre.txt" 2>&1 || true
grep -q " 0% packet loss" "$OUT/ping_pre.txt" || die "host->guest ping not loss-free before the attempt (see ping_pre.txt)"

msh_expect "$CON" "qdiag_cfg" 'QPILOT_CFG image=' 10 || die "qdiag_cfg: no response"
msh_expect "$CON" "qdiag_selftest" 'QPD_SELFTEST_RESULT' 30 || die "qdiag_selftest: no result"
tr -d '\r' < "$CON" | grep -q "QPD_SELFTEST_RESULT PASS checks=56 failed=0 image=$ID" || die "firmware self-test did not pass"
msh_expect "$CON" "instr_tier full" 'instr: tier=full' 10 || die "instr_tier full: no confirmation"
msh_expect "$CON" "instr_interval $QP_INTERVAL_MS" "instr: interval=${QP_INTERVAL_MS}ms \\(2 ticks\\)" 10 || die "instr_interval: no confirmation"
msh_expect "$CON" "instr_reset $RID" "accumulators reset, run_id=$RID" 10 || die "instr_reset: no confirmation"

# ---- host receiver + telemetry ----
tmux new-session -d -s "$SRV_SESSION" "stdbuf -oL iperf -s -p $IPERF_PORT -i 1 -y C > '$CSV' 2> '$OUT/host_iperf.stderr'"
for i in $(seq 1 50); do [ -n "$(ss -Hltn "sport = :$IPERF_PORT")" ] && break; sleep 0.2; done
[ -n "$(ss -Hltn "sport = :$IPERF_PORT")" ] || die "host iperf server not listening on $IPERF_PORT"
# exact process name: `pgrep -f` could match the sh -c / stdbuf wrapper instead
IPID="$(pgrep -x iperf | head -1)"
[ -n "$IPID" ] && tr '\0' ' ' < "/proc/$IPID/cmdline" | grep -q -- "-s -p $IPERF_PORT" \
  || die "could not identify the host iperf server process"
QPID="$(qemu_pid)"
note host_iperf_pid "$IPID"; note host_iperf_cmdline "$(tr '\0' ' ' < "/proc/$IPID/cmdline")"
python3 "$FORMAL_SCRIPTS/hostmon.py" "$QPID" "$IPID" "$OUT/hostmon.csv" &
HMPID=$!
note hostmon_pid "$HMPID"

tc -s qdisc show dev tap0 > "$OUT/qdisc_pre.txt" 2>&1
tap0_stats > "$OUT/tap0_stats_pre.txt"
{
  echo "utc=$(utc)"; echo "loadavg=$(cat /proc/loadavg)"
  echo "-- top cpu"; ps -eo pid,pcpu,pmem,comm --sort=-pcpu | head -10
  echo "-- other benchmark processes"; pgrep -fa "iperf|qemu-system|scons|hostmon" || true
  echo "-- established tcp"; ss -Htn state established || true
} > "$OUT/host_pre.txt" 2>&1
sleep 2

# ---- measurement ----
note measurement_started 1
note client_cmd_utc "$(utc)"
note client_cmd_unix "$(date +%s.%N)"
OFF="$(log_size "$CON")"
CLIENT_OFF="$OFF"
msh "iperf -c $HOST_IP -p $IPERF_PORT"
wait_log "$CON" "$OFF" 'instr: sampler armed' 20 || die "sampler did not arm"
wait_log "$CON" "$OFF" 'qpilot: setsockopt\(IPPROTO_TCP,TCP_NODELAY,1\)' 20 || die "no TCP_NODELAY report"
for i in $(seq 1 40); do [ -s "$CSV" ] && break; sleep 0.5; done
[ -s "$CSV" ] || die "host CSV empty 20 s after client start"
note first_host_row_utc "$(utc)"

# Amendment 02: stop only when BOTH the host CSV reached 60 s AND the guest has
# printed its 12th 5-second client report (>= 60 guest-s); timeout 150 s host.
reached=0
STOPINFO=""
for i in $(seq 1 300); do
  if STOPINFO="$(stop_conditions "$CSV" "$CON" "$CLIENT_OFF")"; then reached=1; break; fi
  sleep 0.5
done
note stop_rule dual_clock_A02
note duration_reached "$reached"
note host_end_s_at_stop "$(echo "$STOPINFO" | grep -oP 'host_end=\K\S+')"
note guest_reports_at_stop "$(echo "$STOPINFO" | grep -oP 'guest_reports=\K\S+')"
note stop_cmd_utc "$(utc)"
OFF="$(log_size "$CON")"
msh "iperf --stop"
wait_log "$CON" "$OFF" 'Disconnected, iperf server shut down!' 60 || note disconnect_message_seen 0
for i in $(seq 1 60); do
  awk -F, 'NF>=9 { split($7,t,"-"); if (t[2]-t[1] > 1.6) f=1 } END { exit !f }' "$CSV" && break
  sleep 0.5
done
note disconnected_utc "$(utc)"

tc -s qdisc show dev tap0 > "$OUT/qdisc_post.txt" 2>&1
tap0_stats > "$OUT/tap0_stats_post.txt"
verify_netem "$QP_DELAY_MS" > "$OUT/netem_post.log" 2>&1 || note netem_post_ok 0
kill "$HMPID" 2>/dev/null || true; HMPID=""
sleep 0.5
tmux kill-session -t "$SRV_SESSION" 2>/dev/null || true
note measurement_window_closed_utc "$(utc)"

# ---- guest-side evidence ----
msh_expect "$CON" "instr_dump" "^\\{\"run_id\":\"$RID\".*\\}" 20 || die "instr_dump: no JSON"
sleep 3
msh_expect "$CON" "instr_dump" "^\\{\"run_id\":\"$RID\".*\\}" 20 || die "second instr_dump: no JSON"
msh_expect "$CON" "qdiag_dump" "QPD_DUMP \\{\"run_id\":\"$RID\".*\\}" 20 || die "qdiag_dump: no JSON"
msh_expect "$CON" "instr_trace 1" "INSTR_TRACE_END run_id=$RID" 300 || die "instr_trace: no END marker"
msh_expect "$CON" "qdiag_trace 1" "QPD_TRACE_END run_id=$RID" 300 || die "qdiag_trace: no END marker"
sleep 0.5
qemu_quit
note qemu_stopped_utc "$(utc)"

python3 "$QP_SCRIPT_DIR/parse_console.py" attempt "$CON" --run-id "$RID" --out-dir "$OUT" > "$OUT/parse.log" 2>&1 \
  || { cat "$OUT/parse.log"; die "console parse reported problems"; }
note outcome COMPLETED
log "== attempt $RID complete; gate with gate_attempt.py =="
