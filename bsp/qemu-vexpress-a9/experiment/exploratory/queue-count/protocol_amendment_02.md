# Protocol amendment 02 — dual-clock stop rule

| Item | Value |
|---|---|
| Amends | `protocol.md` v1 (`63d5d17`) as amended by `protocol_amendment_01.md` (`68a9a4c`) |
| Resulting version | **v1 + A01 + A02** (recorded as `protocol_version` in `processed/summary.json`) |
| Date | 2026-11-27 |
| Decided by | the user, explicitly, choosing among options put to them after the smoke run |
| Committed | in the commit that adds this file — before any of the 8 real attempts |

## Evidence state when the amendment was made

- **No real attempt has run.** `raw_logs/queue_count_pilot/attempts/` contains only
  `qpilot_smoke_A3`. The smoke run is excluded from every statistic by the v1 rules.
- The smoke run (commit `7aa464d`) is **INVALID**, by the pilot's N19 rule only:
  guest sample span 58.75 s < 59.0 s. 42 of 43 gate checks passed.
- What informed this amendment is a **validity** property of the smoke run: the
  guest tick clock advanced at 0.973 of host time (58.75 s over a 60.4 s host
  connection, no stall). In the 24 archived 4096-B formal-pilot runs the ratio is
  0.997–1.000. No outcome criterion, threshold or prediction is touched. The smoke
  run's outcome-type metrics exist in `processed/qpilot_smoke_A3.metrics.json` because
  `analyse.py` computes them for every attempt. They played no part in this decision
  and remain excluded.

## The change

v1 `protocol.md` §7 stops the transfer "when the host CSV shows the 59–60 s row". The
gate, however, measures the N19 span and the `[3,60)` analysis window in **guest**
ticks. When the guest clock runs slow, a host-time stop leaves the guest window
incomplete. That is the incompatibility the smoke run exposed.

From v1 + A01 + A02, `run_attempt.sh` sends `iperf --stop` only when **both** of these
hold:

1. **Host clock:** the host CSV contains a per-second row ending at ≥ 60.0 s (the v1
   condition, unchanged).
2. **Guest clock:** after `iperf -c`, the guest console has printed at least **12**
   of netutils-iperf's own periodic client reports (`iperfcNN: x Mbps!`). The client
   prints one each time ≥ 5 s of guest ticks have passed since the previous report,
   measured from just after connect (`iperf.c`, `tick2 - tick1 >= RT_TICK_PER_SECOND*5`).
   The 12th report therefore marks ≥ 60 guest-seconds of transfer.

The same rule applies to every cell. The harness still polls only the console log and
the host CSV, at the same intervals. The reports are existing client output, so
nothing new is printed. Safety timeout: if both conditions are not met within 150 s
of host time after `iperf -c`, the harness stops anyway and records
`duration_reached=0`. The gate then marks the attempt INVALID
(`duration_reached_flag`), so it is kept, not replaced.

## What does not change

The N19 floor (guest span ≥ 59.0 s), the `[3,60)` guest window and the
`3 ≤ t_start < 60` host window, the 60 s nominal duration (now enforced on both
clocks), every validity check, the decision rule as amended by A01 and all its
thresholds, the matrix, images, `schedule.csv` order and run_ids, repetitions, and
attempt accounting. Also unchanged: **one smoke run only**. The smoke run is not
repeated under A02, so `qpilot_A1_1` is the first run of the new stop rule.

## Consequences

- The host connection will last a little longer than 60 s whenever the guest clock is
  slow (about 61.7 s at the observed 0.973). Data after 60 s on either clock lies
  outside both analysis windows, as in v1.
- Each attempt records which condition was met last. `meta.txt` gets
  `stop_rule=dual_clock_A02`, `guest_reports_at_stop` and `host_end_s_at_stop`. Per
  cell, the guest/host clock ratio is reported descriptively.
- Superseded v1 text: §7 "stop when the host CSV shows the 59–60 s row" (the host
  condition survives as condition 1).

## Code and test changes made with this amendment

- `scripts/qp_lib.sh`: `stop_conditions` (both conditions from the console log and the
  host CSV). `scripts/run_attempt.sh` uses it, with the 150 s timeout, and records the
  values above.
- `scripts/test_stop_rule.sh`: checks the condition on synthetic files (each condition
  alone is not enough; both are) and on the real smoke-run files. There the host
  condition held at the moment v1 stopped, but the guest had printed only 11 reports,
  so A02 would not have stopped there.
- `scripts/analyse.py`: `protocol_version` = `v1+A01+A02`. The guest/host clock ratio
  is added as a descriptive per-attempt metric.
