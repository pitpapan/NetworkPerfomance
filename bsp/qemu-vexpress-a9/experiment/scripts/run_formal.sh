#!/bin/bash
# Run ONE alpha-1 attempt end to end and preserve every raw artefact under
# docs/tfg_evidence/raw_logs/formal_alpha/attempts/<run_id>/.
#
# Usage: run_formal.sh <run_id> <L0|L1|L2|STOCK|PINNED> <delay_ms> <kind> \
#            [<slot_id> <attempt_number> <rep>]
#   kind = formal | readiness
#
# Protocol: experiment/alpha_protocol.md. Never overwrites (refuses an
# existing run_id directory), never retries, never edits a raw file after
# writing it. It does not classify the attempt: record_formal.sh (the formal
# collector) does that from the files written here. The attempt "starts"
# when `iperf -c` is typed at the guest prompt (meta measurement_started=1);
# a failure before that is recorded as ABORTED_PREMEASUREMENT.
#
# While the transfer runs this script polls two small files (console log,
# host CSV) every 0.5 s and does nothing else; hostmon.py samples /proc at
# 1 Hz. Adapted from the audited queue-count runner
# (2733eeb:.../queue-count/scripts/run_attempt.sh): pipe-pane console capture,
# dual-clock stop, pre/post qdisc snapshots. Added for alpha-1: 180 s
# watchdog, 0-ms netem representation, image identity, process identity from
# this attempt's own tmux panes, guest/host stop bookkeeping. Added for
# alpha-1.1 (section 9): datasets (FX_DATASET; formal_alpha is closed) and the
# post-transfer guest `netstat` used by the connection cross-check.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/formal_lib.sh"

RID="${1:?Usage: run_formal.sh <run_id> <config> <delay_ms> <formal|readiness> [slot attempt rep]}"
CFG="${2:?config}"
DELAY="${3:?delay_ms}"
KIND="${4:?kind}"
SLOT="${5:-}"
ATT="${6:-1}"
REP="${7:-0}"
[[ "$RID" =~ ^[A-Za-z0-9_]{1,31}$ ]] || die "run_id must be [A-Za-z0-9_]{1,31}"
[[ "$KIND" =~ ^(formal|readiness)$ ]] || die "kind must be formal|readiness"
case "$DELAY" in 0|50|100|200|500) ;; *) die "delay must be 0/50/100/200/500";; esac
IMG="$(config_image "$CFG")"
read -r SND_BUF QUEUELEN SEG <<<"$(config_params "$CFG")"
ROW="$(awk -F, -v c="$CFG" -v r="$DELAY" '$3==c && $7==r {print; exit}' "$MATRIX_CSV")"
[ -n "$ROW" ] || die "no matrix cell for config=$CFG delay=$DELAY"
CELL="$(echo "$ROW" | cut -d, -f1)"; SET="$(echo "$ROW" | cut -d, -f2)"
ELF="$FX_IMG/$IMG.elf"
OUT="$FX_ATTEMPTS/$RID"
[ -e "$OUT" ] && die "run_id $RID already used ($OUT exists); allocate a new run_id"
[ "$FX_CLOSED" = 1 ] && die "dataset formal_alpha (the archived alpha-1 campaign) is closed; set FX_DATASET=<new name> to collect a new dataset (alpha_protocol.md section 9)"
mkdir -p "$OUT"
META="$OUT/meta.txt"
CON="$OUT/console.log"
CSV="$OUT/host_iperf.csv"
SRV_SESSION="fx_srv"
HMPID=""
IPID=""
note() { echo "$1=$2" >> "$META"; }

note run_id "$RID"; note kind "$KIND"; note protocol_version "$PROTOCOL_VERSION"
note cell_id "$CELL"; note set "$SET"; note config "$CFG"; note image "$IMG"; note delay_ms "$DELAY"
note rep "$REP"; note slot_id "$SLOT"; note attempt_number "$ATT"
note tcp_snd_buf "$SND_BUF"; note tcp_snd_queuelen "$QUEUELEN"; note memp_num_tcp_seg "$SEG"
note sampling_interval_ms "$FX_INTERVAL_MS"; note watchdog_s "$FX_WATCHDOG_S"
note harness_git_head "$(git -C "$RTT_ROOT" rev-parse HEAD)"
# harness = code/config that defines the measurement (same list as run_formal_campaign.py HARNESS_PATHS);
# data files (results, ledger, raw evidence) legitimately change during the campaign.
note harness_git_dirty "$(git -C "$RTT_ROOT" status --porcelain --untracked-files=all -- \
  bsp/qemu-vexpress-a9/experiment/scripts bsp/qemu-vexpress-a9/experiment/deps \
  bsp/qemu-vexpress-a9/experiment/alpha_protocol.md bsp/qemu-vexpress-a9/experiment/manifest.yaml \
  bsp/qemu-vexpress-a9/experiment/run_matrix.csv bsp/qemu-vexpress-a9/experiment/formal_schedule.csv \
  bsp/qemu-vexpress-a9/applications components bsp/qemu-vexpress-a9/rtconfig.h bsp/qemu-vexpress-a9/.config | wc -l)"
note started_utc "$(utc)"
note measurement_started 0

best_effort_guest_evidence() {
  # After a failure DURING measurement: try to keep what the guest holds.
  tmux has-session -t "$FX_SESSION" 2>/dev/null || return 0
  msh "iperf --stop"; sleep 3
  msh_expect "$CON" "instr_dump" "^\\{\"run_id\":\"$RID\".*\\}" 15 || true
  sleep 1
  msh_expect "$CON" "instr_dump" "^\\{\"run_id\":\"$RID\".*\\}" 15 || true
  msh_expect "$CON" "instr_trace 1" "INSTR_TRACE_END run_id=$RID" 200 || true
}

finish() {
  local rc=$?
  set +e
  if [ "$rc" -ne 0 ] && grep -q '^measurement_started=1' "$META"; then
    [ -s "$OUT/qdisc_post.txt" ] || tc -s qdisc show dev tap0 > "$OUT/qdisc_post.txt" 2>&1
    [ -n "$HMPID" ] && kill "$HMPID" 2>/dev/null
    tmux kill-session -t "$SRV_SESSION" 2>/dev/null
    best_effort_guest_evidence
  fi
  [ -n "$HMPID" ] && kill "$HMPID" 2>/dev/null
  tmux kill-session -t "$SRV_SESSION" 2>/dev/null
  qemu_quit >/dev/null 2>&1
  if [ "$rc" -ne 0 ] && grep -q '^measurement_started=1' "$META" && [ -s "$CON" ]; then
    python3 "$FX_SCRIPT_DIR/parse_formal_console.py" attempt "$CON" --run-id "$RID" --out-dir "$OUT" \
      > "$OUT/parse.log" 2>&1
  fi
  note ended_utc "$(utc)"
  note harness_exit_code "$rc"
  if [ "$rc" -ne 0 ]; then
    if grep -q '^measurement_started=1' "$META"; then note outcome FAILED_DURING_MEASUREMENT
    else note outcome ABORTED_PREMEASUREMENT; fi
  fi
  exit "$rc"
}
trap finish EXIT
trap 'exit 130' INT TERM

log "== $KIND attempt $RID: $CELL $CFG (image $IMG) delay=${DELAY}ms slot=$SLOT attempt=$ATT -> $OUT =="
"$FX_SCRIPT_DIR/formal_preflight.sh" "$IMG" > "$OUT/preflight.log" 2>&1 \
  || { tail -5 "$OUT/preflight.log"; die "preflight failed (see preflight.log)"; }
WANT="$(registered_image_sha "$IMG")"
GOT="$(sha "$ELF")"
note image_sha256 "$GOT"; note image_sha256_registered "$WANT"
[ -n "$WANT" ] && [ "$GOT" = "$WANT" ] || die "image $ELF sha256 $GOT != registered $WANT"
note sd_bin_sha256_pre "$(sha "$BSP_DIR/sd.bin")"

# ---- netem: only via the approved wrapper, verified after the change ----
{
  echo "before:"; tc qdisc show dev tap0 2>&1
  echo "apply/verify for ${DELAY} ms:"
  set_netem "$DELAY"
} > "$OUT/netem_pre.log" 2>&1 && note netem_pre_ok 1 \
  || { note netem_pre_ok 0; die "netem is not the ${DELAY} ms representation (see netem_pre.log)"; }

# ---- boot ----
qemu_boot "$ELF" "$CON"
wait_log "$CON" 0 'msh />' 90 || die "no msh prompt within 90 s"
for i in $(seq 1 20); do FX_QEMU_PID="$(qemu_pid_of_session "$ELF" || true)"; [ -n "$FX_QEMU_PID" ] && break; sleep 0.25; done
[ -n "$FX_QEMU_PID" ] || die "could not identify this attempt's qemu-system-arm"
note qemu_pid "$FX_QEMU_PID"; note qemu_cmdline "$(tr '\0' ' ' < /proc/$FX_QEMU_PID/cmdline)"
note booted_utc "$(utc)"
sleep 1

ping -c 10 -i 0.5 -W 2 "$GUEST_IP" > "$OUT/ping_pre.txt" 2>&1 || true
grep -q " 0% packet loss" "$OUT/ping_pre.txt" || die "host->guest ping not loss-free (see ping_pre.txt)"

msh_expect "$CON" "instr_tier full" 'instr: tier=full' 10 || die "instr_tier full: no confirmation"
msh_expect "$CON" "instr_interval $FX_INTERVAL_MS" "instr: interval=${FX_INTERVAL_MS}ms \\(${FX_INTERVAL_TICKS} ticks\\)" 10 \
  || die "instr_interval: no confirmation"
msh_expect "$CON" "instr_reset $RID" "accumulators reset, run_id=$RID" 10 || die "instr_reset: no confirmation"

# ---- host receiver (dedicated to this attempt) + telemetry ----
tmux new-session -d -s "$SRV_SESSION" "exec stdbuf -oL iperf -s -p $IPERF_PORT -i 1 -y C > '$CSV' 2> '$OUT/host_iperf.stderr'"
for i in $(seq 1 50); do [ -n "$(ss -Hltn "sport = :$IPERF_PORT")" ] && break; sleep 0.2; done
[ -n "$(ss -Hltn "sport = :$IPERF_PORT")" ] || die "host iperf server not listening on $IPERF_PORT"
IPID="$(tmux display-message -p -t "$SRV_SESSION" '#{pane_pid}' 2>/dev/null || true)"
[ -n "$IPID" ] && [ "$(cat /proc/$IPID/comm 2>/dev/null)" = "iperf" ] \
  && tr '\0' ' ' < "/proc/$IPID/cmdline" | grep -q -- "-s -p $IPERF_PORT -i 1 -y C" \
  || die "could not identify this attempt's host iperf server (pane pid '$IPID')"
note host_iperf_pid "$IPID"; note host_iperf_cmdline "$(tr '\0' ' ' < "/proc/$IPID/cmdline")"
python3 "$FX_SCRIPT_DIR/hostmon.py" "$FX_QEMU_PID" "$IPID" "$OUT/hostmon.csv" &
HMPID=$!
note hostmon_pid "$HMPID"

tc -s qdisc show dev tap0 > "$OUT/qdisc_pre.txt" 2>&1
tap0_stats > "$OUT/tap0_stats_pre.txt"
{
  echo "utc=$(utc)"; echo "loadavg=$(cat /proc/loadavg)"
  echo "-- top cpu"; ps -eo pid,pcpu,pmem,stat,comm --sort=-pcpu | head -12
  echo "-- benchmark-like processes"; pgrep -fa "iperf|qemu-system|scons|hostmon" || true
  echo "-- editor / agent processes"; pgrep -fa "vscode-server|claude" | cut -c1-160 || true
  echo "-- established tcp"; ss -Htn state established || true
} > "$OUT/host_pre.txt" 2>&1
sleep 2

# ---- measurement ----
note measurement_started 1
note client_cmd_utc "$(utc)"
T0="$(date +%s.%N)"; note client_cmd_unix "$T0"
OFF="$(log_size "$CON")"
CLIENT_OFF="$OFF"
msh "iperf -c $HOST_IP -p $IPERF_PORT"
wait_log "$CON" "$OFF" 'instr: sampler armed' 20 || die "sampler did not arm"
for i in $(seq 1 40); do [ -s "$CSV" ] && break; sleep 0.5; done
[ -s "$CSV" ] || die "host CSV empty 20 s after client start"
note first_host_row_utc "$(utc)"

# Dual-clock stop: host CSV row ending >= 60.0 s AND >= 12 guest 5-s reports.
# Watchdog: 180 s host-elapsed from `iperf -c`.
reached=0; host_met=""; guest_met=""; STOPINFO=""
while :; do
  if STOPINFO="$(stop_conditions "$CSV" "$CON" "$CLIENT_OFF")"; then reached=1; fi
  he="$(echo "$STOPINFO" | grep -oP 'host_end=\K\S+')"; gr="$(echo "$STOPINFO" | grep -oP 'guest_reports=\K\S+')"
  now="$(date +%s.%N)"
  [ -z "$host_met" ] && awk -v h="$he" -v H="$FX_STOP_HOST_S" 'BEGIN{exit !(h+0>=H+0)}' && host_met="$now"
  [ -z "$guest_met" ] && [ "${gr:-0}" -ge "$FX_STOP_GUEST_REPORTS" ] && guest_met="$now"
  [ "$reached" = 1 ] && break
  awk -v n="$now" -v t="$T0" -v W="$FX_WATCHDOG_S" 'BEGIN{exit !(n-t>=W)}' && break
  sleep 0.5
done
note stop_rule dual_clock_alpha1
note duration_reached "$reached"
if [ "$reached" = 1 ]; then
  if awk -v a="$host_met" -v b="$guest_met" 'BEGIN{exit !(a>b)}'; then note stop_met_last host
  elif awk -v a="$host_met" -v b="$guest_met" 'BEGIN{exit !(b>a)}'; then note stop_met_last guest
  else note stop_met_last both; fi
else
  note stop_met_last watchdog
fi
note host_end_s_at_stop "$he"; note guest_reports_at_stop "$gr"
note host_met_unix "$host_met"; note guest_met_unix "$guest_met"
note stop_cmd_utc "$(utc)"; note stop_cmd_unix "$(date +%s.%N)"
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
if verify_netem "$DELAY" > "$OUT/netem_post.log" 2>&1; then note netem_post_ok 1; else note netem_post_ok 0; fi
kill "$HMPID" 2>/dev/null || true; HMPID=""
sleep 0.5
tmux kill-session -t "$SRV_SESSION" 2>/dev/null || true
for i in $(seq 1 20); do [ -d "/proc/$IPID" ] || break; sleep 0.2; done
note measurement_window_closed_utc "$(utc)"
[ "$reached" = 1 ] || die "watchdog: dual-clock stop condition not met within ${FX_WATCHDOG_S} s"

# ---- guest-side evidence ----
msh_expect "$CON" "instr_dump" "^\\{\"run_id\":\"$RID\".*\\}" 20 || die "instr_dump: no JSON"
sleep 3
msh_expect "$CON" "instr_dump" "^\\{\"run_id\":\"$RID\".*\\}" 20 || die "second instr_dump: no JSON"
msh_expect "$CON" "instr_trace 1" "INSTR_TRACE_END run_id=$RID" 300 || die "instr_trace: no END marker"
sleep 0.5
# alpha-1.1 (section 9): the guest's own TCP PCB list, taken after the transfer
# has ended and the evidence is collected, so it cannot touch either window.
# The client closed actively, so its PCB is still listed (FIN-WAIT or
# TIME-WAIT, 2*TCP_MSL = 120 s). The collector requires exactly one guest PCB to
# the receiver whose local port equals the host capture's client port. A
# missing listing is recorded, not fatal: the collector makes it INVALID.
if msh_expect "$CON" "netstat" "^TIME-WAIT PCB states:" 20; then sleep 1; note guest_netstat_seen 1
else note guest_netstat_seen 0; fi
qemu_quit
note qemu_stopped_utc "$(utc)"
note sd_bin_sha256_post "$(sha "$BSP_DIR/sd.bin")"

python3 "$FX_SCRIPT_DIR/parse_formal_console.py" attempt "$CON" --run-id "$RID" --out-dir "$OUT" > "$OUT/parse.log" 2>&1 \
  || { cat "$OUT/parse.log"; die "console parse reported problems"; }
note outcome COMPLETED
log "== $RID complete; classify with record_formal.sh =="
