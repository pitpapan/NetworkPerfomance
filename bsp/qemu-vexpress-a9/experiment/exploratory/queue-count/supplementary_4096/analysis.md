# Supplementary 4096-B comparison: results, goodput-timing check, assessment

**Outcome: both supplementary attempts are INVALID under the unchanged gate. The
pre-registered Q comparison is NOT EVALUABLE.** The original pilot verdict stays
**INCONCLUSIVE** and is not touched by anything here.

Pre-registration: `protocol.md` (commit `d94e968`, before either attempt). Exploratory
only: nothing here is Phase 1 evidence or a thesis claim. Labels follow
`../protocol.md` §2: SOURCE / OBSERVED / UNVERIFIED. Derived files: `results.csv`
and `processed/`, written by the unchanged `analyse.py --schedule supplementary_4096/schedule.csv --out supplementary_4096`.
The `evaluation` block in `processed/summary.json` reads `NOT_EVALUATED` because there
is no valid attempt. As registered, it is not applicable either way.

> **Audit-corrected 2026-11-30 (`../final_audit.md`).** Wording only. Superseded text is
> struck through and followed by a tagged correction **[Audit K*n*]**. Both attempts
> remain INVALID, and the original verdict remains INCONCLUSIVE.

---

## 1. Goodput time denominator: code verification

The inspection is read-only. No code was changed.

**1. Receiver clock. Yes.** The host receiver is
`stdbuf -oL iperf -s -p 5001 -i 1 -y C` (`scripts/run_attempt.sh:94`), GNU iperf
2.1.9 on the Ubuntu host. Its per-second interval rows are timed by the receiving
host. `analyse.py` `metrics()`, block "host throughput" (`scripts/analyse.py:136-150`):

- reads the rows through `gate_attempt.host_connections()` (`scripts/gate_attempt.py:79-96`);
- `host_connections()` calls the formal `interval_gate.load_connections()`
  (`experiment/scripts/interval_gate.py:60`), which drops the summary row
  (`b - a > 1.6`, `:87`);
- keeps the rows with `G.DISCARD_S <= t_start < G.DURATION_S` (`analyse.py:142`;
  `DISCARD_S = 3`, `DURATION_S = 60`, `gate_attempt.py:43-44`);
- and reports `tput_window_mbps = mean(per-row bps) / 1e6` (`analyse.py:144`).

No guest timestamp enters this number.

**2. Start and end events.**
- **Origin.** t = 0 is iperf's own per-connection start on the receiver. Whether
  iperf 2.1.9 takes that at accept() or at the first read is internal to iperf. Its
  source is not on this host, so this is **NOT VERIFIED from source**.
- **Window.** It runs from the start of interval `3.0-4.0` to the end of interval
  `59.0-60.0`, i.e. host t = 3.0 s to t = 60.0 s.
- **Rows are exactly 1.0 s (OBSERVED).** In all 11 archived attempts the window holds
  exactly **57 rows**, every one 1.0 s wide, and `bps == bytes × 8` holds exactly for
  every 1-s row. The only row where it does not is the final partial row, e.g.
  `60.0-60.9` (an actual 0.929 s in `qpilot_A1_1`), and that row lies outside the
  window.
- **Result.** `tput_window_mbps` = (bytes received in host [3, 60) s) × 8 / **57 s**.
  This reproduces every reported value to 6 significant digits (e.g. `qpilot_A1_1`
  2.469672, `qpilot_sup_A2_1` 2.521952).

**3. Analysis window.**
- **Goodput:** host [3, 60) s on the receiver clock, as above.
- **Guest-state metrics:** the guest-tick window [t0 + 3 s, t0 + 60 s), where t0 is
  the first sampler tick (`analyse.py:154-157`; the formal `mech_*` window comes from
  the unmodified `compute_discard_windowed_mechfrac.py`). The sampler is attached
  right after connect (`packages/netutils-latest/iperf/iperf.c:243-244`).
- **Not used for interpretation:** `tput_total_mbps`, iperf's summary row over the
  whole connection, including the first 3 s and the tail after 60 s
  (`analyse.py:147-150`). It is reported only.

**4. Dual-clock (A02) changed the stop instant only.**
`stop_conditions()` (`scripts/qp_lib.sh:199-216`), used at `run_attempt.sh:131-144`,
delays `iperf --stop` until two things hold: a host row ends at ≥ 60.0 s, **and** the
guest has printed ≥ 12 of its 5-s client reports. Those reports are timed in guest
ticks (`iperf.c:258-274`). The guest reports are not used in any goodput figure, and
the window is still 57 host-seconds. What A02 changes is the connection length
(`host_duration_s`, and therefore `tput_total_mbps`): 60.6–63.9 s in the original
attempts, 82.7 s in `qpilot_sup_A1_1`. The only other thing it added is a
descriptive guest/host clock ratio (`analyse.py:429-430`). **The denominator did not
change.**

**5. Inconsistencies relevant to interpretation.** None is a defect in the goodput
calculation, so nothing was modified.
- **(a) Two clocks, two windows.** Host goodput and guest state are windowed on
  different clocks with slightly different origins. When the guest clock runs slow
  (ratio r < 1), ~~guest [3, 60) covers roughly host [3, 60/r].~~
  - ~~Valid original attempts, r = 0.959–0.996: the guest window ends up to about 2.5 s
    after the host window (`qpilot_A4_2`).~~
  - ~~`qpilot_sup_A1_1`, r = 0.733: it ends about 22 s after.~~
  - ~~So a joint statement ("goodput X while the sender was in state Y") is
    time-aligned only to within that margin. That is immaterial for steady runs (host
    CV ≤ 2–3 %). It is material for disturbed runs, which here are INVALID anyway.~~
  - **[Audit K9]** The 60/r mapping assumes a uniform guest clock rate, which is not
    established; tick loss is bursty. From the stop-poll record, the guest window
    ended **no later than** 0.75–2.98 s after the host window in the valid attempts,
    4.00 s in `qpilot_A1_2` and 22.80 s in `qpilot_sup_A1_1`. No lower bound and no
    start offset can be derived (`../final_audit.md` §2). The two windows are **not
    established** to cover the same real interval. Joint host/guest statements are
    descriptive juxtapositions; whether a ≤ 3-s end offset matters for steady runs is
    unverified, and no correction factor is applied.
- **(b) No gate on guest/host clock rate.** `timing_drift_le_0.5pct`
  (`gate_attempt.py:172-176`) compares the sample count with the guest's *own* tick
  span. A guest clock that is uniformly slow against the host is not flagged:
  `qpilot_A4_2` (r = 0.959) is `VALID_NORMAL`. This does not bias goodput, which is on
  the host clock. It limits only the time alignment in (a).
- **(c) The clock ratio is approximate.** It divides the guest sample span by the
  host connection duration, which includes setup and close. It is descriptive only.

---

## A. Original eight-run dataset (unchanged)

Source: `../analysis.md`, `../results.csv`. Protocol v1 + A01 + A02. All rows are
quoted as recorded.

| Order | Run | Cell (write, Q) | Class | Goodput (Mbps) |
|---|---|---|---|---|
| 1 | `qpilot_A1_1` | A1 (4096, 44) | VALID_NORMAL | 2.4697 |
| 2 | `qpilot_A2_1` | A2 (4096, 88) | VALID_NORMAL | 2.4624 |
| 3 | `qpilot_A3_1` | A3 (32, 44) | VALID_NORMAL | 0.10573 |
| 4 | `qpilot_A4_1` | A4 (32, 88) | VALID_NORMAL | 0.19863 |
| 5 | `qpilot_A4_2` | A4 (32, 88) | VALID_NORMAL | 0.18832 |
| 6 | `qpilot_A3_2` | A3 (32, 44) | VALID_NORMAL | 0.10488 |
| 7 | `qpilot_A2_2` | A2 (4096, 88) | VALID_NORMAL | 2.4503 |
| 8 | `qpilot_A1_2` | A1 (4096, 44) | **INVALID**: drift 3008/3025 (0.56 %), N8 collapse at t≈38–43 s | (2.3104) |

The smoke run (`qpilot_smoke_A3`) is INVALID (N19 span 58.75 s) and is excluded by
design.

**Verdict: INCONCLUSIVE (preserved).** G1, G2 and G4 hold and no STOP condition is
met. G3, the 4096-B control, needs both pairs, and pair 2 has no valid A1.

**Limitations that prevented a conclusive reading:**
1. G3 is not evaluable: `qpilot_A1_2` was lost to a host-contention stall, and the
   protocol does not allow a replacement.
2. There are two attempts per cell, and the 20 % thresholds are screening
   conventions, not tests.
3. Each cell has its own image, so build layout is confounded with cell.
4. Cross-write-size comparisons are descriptive only. Packet rate, CPU cost and the
   receiver's ACK behaviour differ between write sizes; ACK behaviour was not
   measured (no capture).
5. Diagnostic overhead was not measured as a separate arm.
6. All eight attempts ran with a VS Code remote server resident on the 2-vCPU host
   (N22).

---

## B. Supplementary 4096-B comparison (2 attempts, both INVALID)

Run in the registered order (Q = 44, then Q = 88), back to back. Same existing A1/A2
images, whose sha256 values were verified by the harness; netem `delay 100ms`
verified before and after each attempt. Each attempt is reported individually.

| | `qpilot_sup_A1_1` (Q = 44) | `qpilot_sup_A2_1` (Q = 88) |
|---|---|---|
| Order / `iperf -c` (UTC, 2026-11-30) | 1 / 00:53:10 | 2 / 00:55:01 |
| **Validity** | **INVALID**: `timing_drift_le_0.5pct` (3003 samples vs 3031 expected, 0.92 %) | **INVALID**: `gap_max_le_2x_interval` (one 5-tick = 50 ms gap at guest t ≈ 41.8 s; limit 4 ticks) |
| Anomaly | N8 collapse pattern: 5 of 16 bins < 80 % of median (bins 43–63 s) | none |
| Other gate checks | the other 42 of 44 pass | the other 42 of 43 pass |
| Goodput, host [3,60) (Mbps) | 2.1109 (CV 0.224) | 2.5220 (CV 0.034) |
| Window rows < 2.0 Mbps | 19 of 57 (18 consecutive, t = 42–59 s) | 0 (min 2.097 at t = 42 s) |
| Host connection / guest span (s) | 82.7 / 60.60 | 60.8 / 60.32 |
| Guest/host clock ratio | **0.733** | 0.992 |
| `PEND_BYTES` / `snd_buf == 0` | 0.826 / 0.910 | 0.919 / 0.977 |
| `snd_queuelen` max / median, pbufs (limit) **[Audit K2]** | 24 / 24 (44) | 25 / 24 (88) |
| Queue refusals, alloc failures | 0, 0 | 0, 0 |
| pbufs per write; bytes per pbuf in `snd_queuelen` **[Audit K2]** | 2.03; 1365 | 1.75; 1365 |
| Qdisc drops, `nrtx_max` | 0, 0 | 0, 0 |
| QEMU CPU median / max (ms/s) | 384.6 / 541.5 | 259.9 / 653.1 |
| QEMU run-delay p95 / max (ms/s) | **510.7 / 688.7** | 69.3 / 250.5 |
| `load1` max; min CPU idle; steal | 1.73; 0.58; 0 | 1.57; 0.51; 0 |
| Pre-run ping min/avg/max (ms) | 101.6 / 115.9 / 207.6 | 101.2 / 118.2 / 253.6 |

**What happened in `qpilot_sup_A1_1` (OBSERVED).**
- **Degradation.** From host t ≈ 42 s to ≈ 77 s, goodput fell to 1.1–1.9 Mbps.
  QEMU run-delay rose to 300–690 ms/s and the run queue to 4–9 runnable processes.
- **Host CPU not saturated.** Host CPU stayed **56–88 % idle** throughout, with
  reported steal 0.
- **Guest clock lost about 22 s.** The guest reached its 12th 5-s report only at host
  t ≈ 82 s, so the dual-clock stop held the connection open to 82.7 s, as A02
  specifies.
- **Different signature from the original stall.** `qpilot_A1_2` had 1 % idle and 16
  runnable processes. That stall looked like CPU saturation inside the Linux VM; this
  one does not.
- **Cause: UNVERIFIED.** QEMU was runnable but not running while the Linux VM looked
  mostly idle and reported no steal. That is consistent with CPU time being withheld
  below the Linux VM (VirtualBox / physical host), which this setup cannot observe.
  It is the same open hypothesis as `11` N12. **[Audit K6]** "Consistent with" is the
  strongest reading. The signature does not exclude scheduling causes inside the Ubuntu
  VM that were not checked, so the stall's location and cause remain unidentified.

**Host-condition comparability (registered criteria).**
- **C1 PASS.** `vscode_server_process_count=0` in all four snapshots. The VS Code
  server was terminated with the user's authorization before attempt 1, and the
  coordinator ran from a plain ssh session.
- **C2 PASS.** Same `boot_id` (`01ce66ac…`), same harness commit `d94e968` with a
  clean tree, the same coordinator session, back to back (snapshots at
  00:52:56 → 00:56:10 UTC), no package or build activity.
- **Resident processes** (from the snapshots): the coordinator Claude Code process,
  a second Claude Code process suspended on tty1 (PID 4231, state T, no CPU), sshd,
  the idle `iperf3 --server` system daemon, and standard system services.
- **C3 (descriptive).** Attempt 2 had *lower* QEMU CPU (260 ms/s) and run-delay than
  any of the three valid original 4096-B attempts (445–495 ms/s; run-delay p95
  104–173 ms/s), and higher goodput (2.522 vs 2.450–2.470 Mbps). Attempt 1 had the
  highest run-delay p95 recorded in the pilot. **[Audit K10]** Both attempts are
  INVALID, so these values describe the attempts. They are not evidence about host
  state or goodput.

**Comparison of Q: NOT EVALUABLE.** Registered condition V (both attempts valid)
fails. So R_sup and the G3-style screen are not reported as results. Arithmetically,
a ratio of these two attempts would mostly measure the platform degradation inside
attempt 1's window, not Q.

**Descriptive only (both INVALID, not counted):** both attempts, at both Q, show the
same sender state as the valid original 4096-B attempts: byte-limited, queue
high-water 24–25, zero queue refusals. **[Audit K10]**
- **Eligibility.** The attempts are ineligible for the registered comparison and for
  any effect or causal estimate.
- **Descriptive value**, limited to:
  - documenting the disturbance;
  - showing that the qualitative guest-side state matched the valid attempts
    (`snd_buf == 0` most of the time, `snd_queuelen` ≤ 25 pbufs, 0 refusals). That is
    consistency, not replication.
- **`qpilot_sup_A2_1`** failed only the sampling-gap check, but that does not make it
  partly valid.

---

## C. Combined research assessment

**Question:** is the throughput response to increasing Q substantially smaller for
large application writes than for small ones?

**Answer: the evidence points that way, but it is not established.**
- There is one valid large-write pair, against two valid small-write pairs.
- The registered control (G3) could not be evaluated.
- The supplementary attempts added no valid measurement.

### Supported directly by valid measurements

- **Small writes (32 B).** Q 44 → 88 raised goodput ×1.879 and ×1.796. That is two
  counterbalanced pairs, all four attempts valid, one session.
  - The guest's own PCB state shows the queue-count limit binding at Q = 44 (direct,
    instrumented evidence): ~~queue~~ `snd_queuelen` (pbufs) **[Audit K2]** at
    44 in 75–77 % of samples, `snd_buf` 96 % free, blocked on current-queue-full
    refusals in 61–66 % of samples.
  - At Q = 88 that state is relaxed but still present (queue at limit 31–43 %).
  - **[Audit K7]** The ×1.879 / ×1.796 ratios are the observed effect of the Q change,
    which is confounded with the image build. Their magnitude is not attributed to
    queue relief alone: in A4 no write was pending in lwIP in 64–76 % of samples, and
    the shares are not decomposed.
- **Large writes (4096 B).** One valid within-session pair, `qpilot_A2_1`/`qpilot_A1_1`
  = ×0.997. `qpilot_A2_2` is valid but unpaired.
  - All three valid large-write attempts were byte-limited at both Q: `snd_buf == 0`
    in 96–98 % of samples, queue high-water 24–25 (below 44, far below 88), zero queue
    refusals. **[Audit K1/K2]** `snd_buf == 0` means the available byte capacity was
    exhausted, the 32768-B buffer fully occupied by sent-but-unacknowledged data. The
    high-water is in pbufs.
  - Goodput was about `TCP_SND_BUF`/RTT (32768 B per 106–107 ms). **[Audit K4]** This
    is throughput-based consistency arithmetic on unaligned windows, not direct
    evidence.
- **Within the original session,** the one valid large-write pair moved −0.3 % while
  both small-write pairs moved +80–88 %. This is a descriptive difference with
  n = 1 vs 2 pairs. It does not meet the registered standard (G3 in both pairs).

### Suggestive but insufficient

- The ×0.997 lies inside the observed run-to-run spread of valid 4096-B attempts
  (0.5 % for A2), and ×1.8 lies far outside any spread observed. With one or two
  attempts per arm, no inference follows from that.
- Both invalid supplementary attempts repeated the byte-limited, non-queue-bound state
  at Q = 44 and Q = 88. That is consistent with the above, but they are INVALID and
  do not count as replications.
- ~~Host state changes absolute large-write goodput by a few percent between sessions.
  Supplementary attempt 2 delivered 2.522 Mbps with about half the QEMU CPU of the
  original A1/A2 attempts (2.450–2.470). That attempt is invalid, so this is only an
  indication. It does show why a cross-session pairing would be confounded at that
  scale.~~ **[Audit K10]** Withdrawn. The only cross-session goodput value comes from
  an INVALID attempt, so it supports no statement about host state shifting goodput.
  Cross-session pairing is excluded on design grounds (`protocol.md` §1), not on this
  evidence.

### Mechanistic explanation (SOURCE, consistent with the observed PCB state; not experimentally demonstrated)

- **Large writes.** A blocking 4096-B write is clipped to `tcp_sndbuf()`
  (`api_msg.c:1542-1553`). The queue-count checks bind only when
  `snd_queuelen ≥ TCP_SND_QUEUELEN` (`tcp_out.c:333-338`), or when the projected
  queue would exceed it (`:621-625`).
  - With about 1365 B per ~~queue entry~~ pbuf (observed), a full 32768-B buffer holds about
    24 ~~entries~~ pbufs **[Audit K2]**, so the byte limit is reached before Q = 44. The
    same bytes are only ≈ 22.4 MSS segments; `snd_queuelen` counts pbufs.
  - Raising Q to 88 therefore relaxes a limit that is not binding, and a near-zero
    response is expected.
- **Small writes.** Under `TCP_NODELAY` with no `MORE` flag, each 32-B write is one
  pbuf (`tcp_out.c:259-265`; `sockets.c:999-1003`; observed 1.000 pbuf per write).
  44 ~~entries~~ pbufs **[Audit K2]** hold 1408 B, far below `snd_buf`, so the queue limit binds first, and
  raising Q raises that cap.
- **Status.** The observed PCB state directly shows *which* constraint was active in
  the measured attempts. The causal statement "Q does not matter for large writes
  because the queue never binds" is a source-level derivation consistent with it. It
  has not been demonstrated by a controlled large-write comparison that met the
  registered standard.

### Unverified hypotheses

- What limits the 32-B sender at Q = 88 during the 64–76 % of samples when it is not
  blocked in lwIP. Per-packet emulation cost is plausible (QEMU CPU 715–830 ms/s);
  guest CPU is not instrumented. **[Audit K5]** The QEMU CPU figure is not evidence of
  a CPU bottleneck. It is summed over QEMU threads, below one core-second per second,
  and expected to rise with packet rate.
- The origin of the platform disturbances. The supplementary signature (high QEMU
  run-delay, mostly idle Linux VM, no reported steal) ~~suggests~~ is compatible with
  **[Audit K6]** a cause below the Linux VM. That cannot be observed here, and in-VM
  scheduling causes that were not checked are not excluded. Location and cause are
  unidentified.
- **VS Code as the cause of `qpilot_A1_2`'s stall is not supported.** The worst
  disturbance in the whole pilot happened with VS Code absent. Stopping VS Code did
  not prevent stalls, though that does not rule out its contribution in the original
  session.
- Whether any of this holds at other RTTs, buffer sizes, or write sizes between 32 and
  4096 B (not tested).

### Is a controlled large-write vs small-write comparison available?

**Only partly.**
- **Within one write size,** the original session gives controlled within-pair
  comparisons: consecutive or counterbalanced attempts, same host state. For large
  writes only one such pair is valid.
- **Across write sizes,** the original session holds host state nominally constant,
  with VS Code resident throughout. But the per-size differences in packet rate, CPU
  load and ACK behaviour are built into the design. Comparing ratios cancels per-size
  constants, not interactions: ~~the 32-B Q = 88 cell runs close to QEMU's CPU
  capacity, the 4096-B cells do not.~~ **[Audit K5]** the 32-B Q = 88 cell has the
  highest QEMU CPU (715–830 ms/s). Whether that is near a capacity limit is not
  established.
- **The supplement** was meant to give a VS Code-free large-write pair. Both attempts
  failed validity. Even if they had passed, no VS Code-free small-write data exist,
  so the cross-write-size comparison would have been cross-session (as `protocol.md`
  §7 registered).

### Implications for the TFG argument

- **lwIP queue configuration.** For the formal 4096-B workload, the evidence (three
  valid exploratory attempts here, plus the formal L2 pilot's high-water of 30–31,
  `11` A3) is consistent with the frozen design's premise that `TCP_SND_QUEUELEN` = 44
  does not bind. That supports treating it as a pinned control (`08`). It does not
  support attributing formal-workload throughput to queue configuration. Queue-count
  limitation is an exploratory, small-write-only observation, and it is a documented
  lwIP property, not a new mechanism.
- **Application data supply.** Write size determines *which* lwIP limit binds: the
  byte buffer at 4096 B, the pbuf queue count at 32 B. At 4096 B the sender is mostly
  blocked on byte space (`PEND_BYTES` 82–84 %), not starved by the application. At
  32 B the formal `mech_*` rule mislabels queue blocking as `app_limited` (N20). Any
  "application-limited" attribution with small writes must be read with N20 in mind.
  **[Audit K3]** Precisely: `app_limited` requires only `snd_buf > 0`, i.e. available
  byte capacity, which does not establish an application supply limitation. The
  `PEND_QFULL` samples (pending write refused at `tcp_out.c:336`, full live queue,
  `snd_buf ≥ 32 B`) are direct counterexamples.
- **Host/platform effects.** They are a recurring threat to validity.
  - 3 of the 10 real attempts (`qpilot_A1_2`, `qpilot_sup_A1_1`, `qpilot_sup_A2_1`)
    are INVALID for timing or stall reasons, and stopping VS Code did not prevent
    this.
  - ~~Host state also shifts absolute goodput by a few percent between sessions.~~
    **[Audit K10]** Withdrawn: not established, because it rests on an INVALID attempt.
  - Single-attempt or few-percent throughput differences on this platform therefore
    cannot be attributed to lwIP configuration.
  - Only large, repeated effects backed by PCB state survive, such as the ×1.8
    small-write effect. That supports the TFG's choice to attribute mechanisms from
    joint sender PCB state rather than throughput correlation.

---

## Record of changes (this supplement)

- **Pre-registered before either attempt (`d94e968`):** `protocol.md`,
  `schedule.csv`, `host_env_snapshot.sh` (new, read-only).
- **Raw evidence:**
  - `docs/tfg_evidence/raw_logs/queue_count_pilot/attempts/qpilot_sup_A1_1/` and
    `.../qpilot_sup_A2_1/`, written by the unchanged harness;
  - `docs/tfg_evidence/raw_logs/queue_count_pilot/supplementary_4096/host_env/*.txt`
    (four snapshots).
- **Derived:** `results.csv`, `processed/*.json` (unchanged `analyse.py`), this file.
- **Host actions:** VS Code server processes terminated before attempt 1 (authorized
  by the user). Netem was not changed (`delay 100ms` throughout, verified). No
  firmware, image, harness, gate, analysis-code or threshold change. The original
  `../results.csv`, `../processed/` and verdict are unchanged.
