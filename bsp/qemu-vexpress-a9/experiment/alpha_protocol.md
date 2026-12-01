# Formal protocol amendment `alpha-1` (prospective)

| Item | Value |
|---|---|
| Date | 2026-11-30 |
| Amends | the formal protocol frozen 2026-10-08 (`manifest.yaml`, `run_matrix.csv`, `scripts/collect_run_meta.sh` at `23e7c1f`) |
| Resulting version | `alpha-1`, written as `protocol_version=alpha-1` into every formal attempt record |
| Authority | the Alpha handoff (`CLAUDE_TFG_ALPHA_PLAN.md`, user-provided), Stage 2; `08_design_rationale.md` still wins on design conflicts |
| Evidence state when written | **No formal observation exists.** `experiment/results.csv` and `experiment/results/` have never been produced; all 19 matrix rows are `pending`, locally and on `origin/clean-benchmark` (`23e7c1f`). Nothing below was informed by formal outcome data. |
| Committed | before the first readiness or formal attempt |

Archived evidence keeps its own definitions: the 20 ms pilot (`13_pilot_20ms.md`),
the Phase 0 archive (`12`) and the closed queue-count study
(`docs/tfg_alpha/queue_count_study/`) are not reclassified under this amendment.

## 1. Research question and its working scope

Registered question (unchanged, `00`/`manifest.yaml`): which sender-side
mechanism(s) limit bulk TCP throughput under controlled added delay, judged from
the sender's own PCB state.

Working scope for the Alpha draft (narrower in causal ambition, same experiment):

> In this RT-Thread/lwIP implementation under the specified virtualized testbed,
> how do configured send-buffer capacity and added path delay affect receiver
> goodput, what sender states are observed, and which explanations are supported
> or remain unresolved?

Mismatch recorded, not resolved here: the repository holds no supervisor-approved
title or institutional proposal. The registered question asks for *attribution*;
the working scope allows attribution to remain `INCONCLUSIVE` while the
measurements stand. No design element changes because of this.

## 2. Sender-state categories: names kept, labels corrected

The instrument (`applications/instr.c`, sampler callback) classifies each sample
in this order. Field names and logic are unchanged; prose and figures use the
labels on the right.

| Raw field | Rule | Label used in Alpha text and figures |
|---|---|---|
| `mech_app_limited` | `snd_buf > 0` | **byte space free** — some send-buffer byte capacity was available at the sample |
| `mech_unsent_pending` | `snd_buf == 0` and `unsent != NULL` | **bytes exhausted, unsent data queued** |
| `mech_ack_pending` | `snd_buf == 0` and `unsent == NULL` | **bytes exhausted, all buffered data sent (awaiting ACK)** |

- Categories 2 and 3 are conditional on category 1 being false. They are not
  counts of every sample holding unsent or unacknowledged data; those quantities
  come from separately recorded fields (`unsent_nonempty_count`,
  `unacked_nonempty_count`, the trace's `unsent`/`inflight` columns).
- "Byte space free" is an observed state, not proof that the application failed
  to supply data. The queue-count study observed a sender blocked on the pbuf
  queue-count limit while byte space was free (`11` N20, audit K3).
- The windowed fractions are recomputed from the trace, where the second test is
  `unsent bytes > 0` (FULL tier) rather than `unsent != NULL`. The whole-run trace
  classification is compared with the firmware's own counters per attempt
  (`trace_vs_dump_mech_match`, reported, not a gate).

## 3. Claims narrowed (apply to all current summaries and the thesis)

1. A sampled `snd_queuelen` high-water below the cap is sampled evidence of
   headroom. It does not exclude brief refusals between samples, nor
   projected-overflow refusals (`tcp_out.c` projection checks) below the cap.
2. `snd_queuelen` counts **pbufs**, not segments (`tcp.h:273`, `opt.h:1208`). The
   segment pool (`MEMP_NUM_TCP_SEG`) and the per-PCB pbuf queue
   (`TCP_SND_QUEUELEN`) are different resources.
3. Guest sample-count consistency (the timing self-check) shows the sampler kept
   pace with the guest's own tick. It does not prove agreement with host wall time
   or the absence of platform stalls.
4. The periodic soft timer gives a packet-independent trigger *design*. Actual
   sampling instants still depend on RT-Thread scheduling and on acquiring the
   lwIP core lock (the tick is read after the lock is released).
5. 32768 is the largest **tested** ladder value. The failure of 65536 (u16
   truncation) does not show that 32768 is the largest feasible value.
6. A sampled zero is an observed zero at the instrument's resolution (20 ms),
   not proof that a state never occurs.
7. Byte-space waits on the blocking write path do not return `ERR_MEM`; only
   pbuf-queue exhaustion does (`08` K11 correction).

No firmware counter is added to keep stronger wording.

## 4. N19 closed prospectively: acceptance contract

| Rule | Value |
|---|---|
| Nominal guest observation | 60 s; analysis window guest-relative `[3,60)` s from the first valid sample (`first_sample_tick`) |
| **Coverage floor** | observed first-to-last valid sample span `sample_span_ticks / tick_per_second` **≥ 59.0 guest-s**; smaller ⇒ `INVALID`, reason `N19 coverage` |
| Recorded separately | nominal window bounds (ticks), first and last retained sample tick, retained sample count, observed span, and whether the last retained sample lies within one sampling interval of the nominal window end (`window_end_observed`). Passing the floor is **not** called complete 60-s coverage |
| Timing drift | `GATE_DRIFT_FRAC = 0.005` **FROZEN** (was a proposal) |
| Gap | `GATE_GAP_FACTOR = 2` **FROZEN** (was a proposal) |
| Stop rule | dual-clock (reused from the audited queue-count amendment A02): `iperf --stop` is sent only when the host CSV holds a per-second row ending at ≥ 60.0 s **and** the guest console has printed ≥ 12 of netutils-iperf's 5-s client reports since `iperf -c`. Polled every 0.5 s. Coverage is still verified afterwards from the trace; twelve reports are not a substitute |
| Watchdog | **180 s host-elapsed** from `iperf -c` for the live transfer phase (no formal timeout existed; the queue-count study's 150 s was its own exploratory value). On expiry the harness stops the transfer, records `duration_reached=0`, and the attempt is `INVALID` with its actual coverage recorded. The watchdog is not a throughput filter |

The 59-s floor is an acceptance convention (already used by the queue-count pilot),
adopted prospectively. It is not a theorem, not clock synchronization, and does not
guarantee the precision objective. Archived pilot data are not re-gated with it.

## 5. Analysis windows and the primary goodput metric

**Primary goodput (host clock).** Receiver bytes in host-relative `[3,60)` s of the
attempt's single connection, × 8, ÷ 57 s. Origin = iperf's per-connection t = 0
(not verified from iperf source). Row rules:

- the window must be covered by exactly the 57 per-second rows with start
  3, 4, …, 59 s and end = start + 1 s (±0.05 s); no duplicate, missing or
  misaligned row;
- iperf writes a zero-byte second as a 6-field short row; such rows count as
  0 bytes (a valid zero is data);
- the trailing partial row (e.g. `60.0-60.8`) and the whole-connection summary
  row lie outside the window and are never used as interval rows;
- if the 57 rows cannot be established the metric is **unavailable** and the
  attempt is `INVALID` (`required output missing: host [3,60) coverage`). There is
  no fallback to the whole-connection mean.

Whole-connection `total_bytes`/`duration_seconds`/`ubuntu_avg_mbps` remain recorded
as diagnostics.

**Guest sender state (guest clock).** `[first_sample_tick + 3 s,
first_sample_tick + 60 s)` in guest ticks, from the trace. Fractions are guest-clock
observations.

**No joint-clock claim.** The two windows have different origins and the clocks run
at different, unmeasured rates (`11` N23). The dual-clock stop guarantees enough
collection on both clocks, not alignment. Alpha reports host-only comparisons and
guest-only observations, plus a descriptive guest-span/host-duration ratio; it does
not compute a joint residual, a platform latency, or a causal percentage.

**Factor naming.** The matrix/CSV column `rtt_ms` is the **configured added one-way
delay** (netem on `tap0` root, host→guest, i.e. on the ACK path for this data
direction). `0` means no netem qdisc at all (the wrapper deletes the root qdisc and
the kernel default `fq_codel` returns), not physically zero RTT. Measured RTT is
recorded separately: ICMP echo host→guest, 10 probes at 0.5-s spacing, immediately
before the transfer (`measured_rtt_ms` = ping average; overlapping probes at 500 ms
are expected, `11` N6).

## 6. Campaign, schedule and validity policy

- 19 cells, **6 accepted repetitions per cell** (114), original factors, registered
  `main`/`platform`/`pinctl` separation. `VALID_NORMAL` and `VALID_ANOMALOUS` both
  fill a slot and enter primary aggregates.
- **Firmware identity.** Four images are built once, before the campaign, from the
  protocol commit: `L0` (also used for `PINNED`, identical configuration
  8196/44/44, as `set_config.sh` already defines `PINNED` as an alias of `L0`),
  `L1`, `L2`, `STOCK`. Their sha256 is recorded under
  `docs/tfg_evidence/raw_logs/formal_alpha/builds/<CFG>/`; each attempt verifies the
  booted ELF against it. No build runs during the campaign.
- **Schedule** (`scripts/make_formal_schedule.py`, seed recorded in
  `formal_schedule.csv`): six rounds. Round *r* holds repetition *r* of every main
  and platform cell, blocked by image (L0/L1/L2 in seeded random order; within a
  block the five delays 0/50/100/200/500 in seeded random order), followed by
  pinning-control round *r*: a STOCK block and a PINNED block in seeded random
  order, each with 50/500 in seeded random order. Every attempt boots a fresh
  QEMU. The order is fixed before measurement and is not changed after outcomes are
  seen.
- **Replacement.** An `INVALID` attempt gets at most one replacement, with a new
  run_id, run immediately after it in the same schedule position. Both records are
  kept. A second `INVALID` in the same slot marks the slot `EXHAUSTED` and **halts
  the driver**; the coordinator decides (with a recorded reason) whether the rest of
  the schedule continues. There is no third attempt.
- A failure before `iperf -c` is issued is `ABORTED_PREMEASUREMENT`: recorded, no
  observation exists, it does not consume the slot's replacement. Two consecutive
  pre-measurement aborts halt the driver.
- Three consecutive `INVALID` attempts across any slots halt the driver
  (infrastructure-failure brake, so an outage does not exhaust slots).
- `VALID_ANOMALOUS` is never replaced. No repetitions are added to reach an expected
  result; no cell requires a positive effect.
- A throughput-collapse flag from N8 alone does not invalidate a compliant attempt
  (unchanged 2026-10-08 semantics). The queue-count pilot's exclusion policy is not
  transplanted.

### Validity gates of `alpha-1` (any failure ⇒ `INVALID`, with its named reason)

Unchanged from `collect_run_meta.sh`: run_id match (dump and trace), sample_count > 0,
bounds (`snd_queuelen_max ≤ TCP_SND_QUEUELEN`, `inflight_max ≤ snd_wnd_max`),
`stale_count = 0`, timing drift and gap (now frozen), trace present/complete/windowed,
N8 data-completeness and connection-index failures, wrong compiled configuration
(boot banner), wrong netem delay, abnormal termination.

Added or changed:

| Gate | Why |
|---|---|
| boot banner **required** (was optional) | identity of the compiled configuration must be evidenced, not assumed |
| booted image sha256 = registered image of the config | fixed firmware identity |
| `instr_interval 20` and `instr_tier full` read back by the firmware; sampler armed exactly once | the firmware default is 100 ms |
| N19 coverage floor (§4) | closes N19 Case C |
| host `[3,60)` coverage (§5) | primary metric must be computable |
| exactly one host connection in the attempt's own capture, from 192.168.10.2 | connection identity (N13), no ordinal pairing |
| stop rule satisfied before the watchdog (`duration_reached=1`) | §4 |
| qdisc **deltas** (post − pre, same qdisc) of drops and overlimits = 0; netem representation verified before and after | counters are cumulative across attempts at the same delay |
| no guest error lines; host iperf stderr empty; detach stopped the sampler (second dump has the same sample count) | abnormal termination evidence |
| harness completed with all required artefacts | missing evidence must not look like a passing zero |

Host telemetry (`hostmon.csv`) and the pre-run process snapshot are recorded per
attempt and are descriptive only.

## 7. Analysis contract (per cell)

Planned repetitions; attempts; counts of `VALID_NORMAL`/`VALID_ANOMALOUS`/`INVALID`/
missing; per-run primary goodput; mean, SD (n−1), CV, min, max; per-run guest-window
state fractions with counts and denominators, their mean/SD across runs; window
`snd_queuelen`, `snd_buf`, `cwnd`, `snd_wnd`, `inflight` and `unsent` summaries
(window values labelled as such, whole-run maxima labelled as such). Runs are the
replication unit. The nominal precision objective (95 % half-width
`t(0.975,n−1)·s/√n ≤ 2` pp per state per cell, `12`) is reported as achieved or not
per cell. No hypothesis tests. Platform and pinning sets are reported separately;
the platform set characterizes this virtualized testbed, not Cortex-A9 hardware;
a small pinning difference is not shown to be equivalence.

## 8. Readiness runs (outside the formal repetitions)

At most two: `L2` at 0 ms and `L2` at 500 ms, run_ids prefixed `ready_`, same
harness and gates. A failed readiness run permits one targeted correction and one
repeat for that condition; continued failure stops live launch with a blocker
report. Any correction is committed before the first formal attempt.

## 9. Prospective amendment `alpha-1.1` and the closed `alpha-1` dataset (2026-11-30, Beta revision)

Recorded after the `alpha-1` campaign was complete (114/114), in response to an
independent review. It changes nothing about the 114 recorded attempts: they stay
`alpha-1`, keep their classifications, and are not re-run (verified by
re-classifying all 114 with the amended collector into a scratch file: every
recorded column identical; the only addition is the note
`guest_host_conn_check=not_recorded_alpha-1`).

**Closed dataset.** The archived campaign (`raw_logs/formal_alpha/`, ledger
`experiment/formal_attempts.csv`, rows `experiment/results.csv`) is closed.
`run_formal.sh`, `build_formal_images.sh` and `run_formal_campaign.py` refuse to add
to it; `run_formal_campaign.py status` reads it without rewriting its checkpoint. A
new dataset is collected with `FX_DATASET=<name>` (`formal_lib.sh`): builds,
attempts, ledger, collector rows, completion markers and checkpoint go to
`docs/tfg_evidence/raw_logs/<name>/`, images to `experiment/images/<name>/`, and
`analyse_formal.py --dataset <name> --out <dir>` analyses it. The schedule, cells,
windows, gates and replacement rules of sections 4–7 are unchanged.

**`alpha-1.1` = `alpha-1` + one identity gate (closes the residual of `11` N13).**
`alpha-1` established connection identity from the host side only: a dedicated
receiver per attempt and exactly one connection from 192.168.10.2 to port 5001 in
its capture. Nothing tied that connection to the guest socket the sampler attached
to. From `alpha-1.1` on, after the transfer and the evidence dumps, the runner issues
the guest's `netstat` (RT-Thread `list_tcps`, compiled into all four registered
images). The collector requires exactly one guest PCB (active or TIME-WAIT) from
192.168.10.2 to 192.168.10.1:5001, and its local port must equal the client port of
the host capture's single connection; a missing listing, a different port, or two
such PCBs make the attempt `INVALID` (named reason "connection identity
(guest/host cross-check)"). The listing is taken after both windows have closed, so
it cannot affect either. Limits: it identifies the guest connection, not the
sampler's own PCB pointer (the instrument does not export its recorded port pair);
the link rests on the guest having exactly one connection to the receiver and the
sampler's per-sample `tcp_active_pcbs` + port-pair validation. Fixture-tested
(`tests/test_alpha.sh` section 4b); **not yet exercised on a live attempt**, because
the Beta revision collected no new measurements. The next readiness run of any new
dataset must exercise it before a formal attempt.

**Analysis additions in the Beta revision (descriptive, post-data, not part of the
registered section 7 contract).** `analyse_formal.py` now also reports: host
telemetry over the transfer period, as per-interval amounts and as rates normalized by elapsed
wall time;
monitor lateness (late intervals, absent stamps); whole-buffer quantization of the
host window; overlap of N8 bins with late monitor intervals; per-run ranges of the
host-side ratio. The precision objective for a category whose value is identical in
every run is reported `not_assessable` instead of `yes`: a zero-width t interval
from zero variance is not zero uncertainty. No validity class, threshold, window or
attribution rule changed.
