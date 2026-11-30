# Exploratory queue-count pilot — analysis

**Verdict (mechanical, pre-registered rule, protocol v1 + A01 + A02): INCONCLUSIVE.**
The single cause is that **G3 (the 4096-B control) is not evaluable**. It needs both
control pairs, and pair 2 has no valid A1 attempt (`qpilot_A1_2` is INVALID, see
below). G1, G2 and G4 all hold; no STOP condition is met. The protocol authorizes no
replacement attempt. Running one would need a separate decision.

> **Audit-corrected 2026-11-30 (`final_audit.md`).** Wording only. Superseded text is
> struck through and followed by a tagged correction **[Audit K*n*]**. Verdict, data,
> validity classes and protocol are unchanged.

Exploratory only: nothing here is Phase 1 evidence or a thesis claim. Labels: SOURCE /
PREDICTION / OBSERVED / UNVERIFIED (`protocol.md` §2). Throughput = host-received
goodput, mean of the per-second rows with 3 ≤ t_start < 60 s. Guest metrics = the
`[3,60)` s window of the guest's own ticks. Derived from `results.csv` and
`processed/*.json`, which `scripts/analyse.py` regenerates from the raw files in
`docs/tfg_evidence/raw_logs/queue_count_pilot/attempts/`.

## Execution and validity (OBSERVED)

`tap0` was set up by the user. Preflight passed with 0 failures. All runs used fresh
boots, netem `delay 100ms` (verified before and after each run), `TCP_NODELAY` ret 0
with the flag on every sample, the cell's write size at the netconn layer, 0 qdisc
drops, `nrtx_max` 0 and 0 allocation failures.

| Order | Run | Cell | Class | Goodput (Mbps) | Guest span (s) | Guest/host clock | Notes |
|---|---|---|---|---|---|---|---|
| 0 | `qpilot_smoke_A3` | A3 | INVALID (smoke, excluded) | 0.1020 | 58.75 | 0.973 | N19 span < 59 s under the v1 host-time stop rule → amendment 02 |
| 1 | `qpilot_A1_1` | A1 | VALID_NORMAL | 2.4697 | 60.66 | 0.996 | |
| 2 | `qpilot_A2_1` | A2 | VALID_NORMAL | 2.4624 | ~~60.25~~ 60.34 **[Audit K12]** | 0.991 | |
| 3 | `qpilot_A3_1` | A3 | VALID_NORMAL | 0.10573 | 60.57 | 0.988 | |
| 4 | `qpilot_A4_1` | A4 | VALID_NORMAL | 0.19863 | 60.26 | 0.994 | |
| 5 | `qpilot_A4_2` | A4 | VALID_NORMAL | 0.18832 | 60.25 | 0.959 | host load up to 2.49, CPU idle down to 5 % |
| 6 | `qpilot_A3_2` | A3 | VALID_NORMAL | 0.10488 | 60.50 | 0.987 | |
| 7 | `qpilot_A2_2` | A2 | VALID_NORMAL | 2.4503 | 60.25 | 0.991 | |
| 8 | `qpilot_A1_2` | A1 | **INVALID** | (2.3104) | 60.49 | 0.947 | timing drift 3008/3025 samples (0.56 % > 0.5 %); N8 collapse at t≈38–43 s |

**Why `qpilot_A1_2` is invalid.** At t ≈ 40–42 s host goodput fell to ~1.0 Mbps while
QEMU was starved. `hostmon` shows run-delay 790 ms/s, 16 runnable processes, 1 % idle
and QEMU CPU 116–133 ms/s; the guest lost 17 samples. This is the B1/R13 platform
pattern (`SUPPORTED_PLATFORM_STALL` class). The trigger is not identified
(UNVERIFIED). **[Audit K6]** "Platform" means only that QEMU was runnable but not
running; where the stall originates (inside the Ubuntu VM or below it) and why are
not identified. A VS Code remote-server instance (16 processes under `~/.vscode-server`,
not started by the pilot) was resident on the host during every run, and its
`cpuUsage.sh` helper appears in this attempt's pre-run snapshot only. Claude Code's own
processes were also resident. The pilot's preflight checked for benchmark and build
processes, not for editor servers (new `11` N22). The attempt is kept as INVALID and
not replaced. **[Audit K8]** That VS Code caused this stall is explicitly weakened: a
larger disturbance occurred on 2026-11-30 (`qpilot_sup_A1_1`) with no `~/.vscode-server`
process before or after it.

Amendment 02 (dual-clock stop) kept every real attempt's guest span ≥ 60.25 s. The
host needed 60–63 s to reach the guest's 12th report. **[Audit K9]** This guarantees
sufficient collection on both clocks. It does not align the host goodput window with
the guest-state window; that alignment is not established (`final_audit.md` §2). The
"Guest/host clock" column is guest sample span / host connection duration, an
approximate average rate over intervals with different endpoints.

## Paired effects (OBSERVED)

| Comparison | Pair 1 | Pair 2 |
|---|---|---|
| A4/A3 goodput (32 B, q 88 vs 44) | 0.19863 / 0.10573 = **×1.879** | 0.18832 / 0.10488 = **×1.796** |
| A2/A1 goodput (4096 B, q 88 vs 44) | 2.4624 / 2.4697 = **×0.997** | not evaluable (A1_2 INVALID) |
| A4 vs A3 windowed queue refusals | 3749 vs 6001 (−38 %) | 3518 vs 6085 (−42 %) |
| refusals per accepted write, A3 → A4 | 0.252 → 0.084 | 0.257 → 0.080 |

Between-run spread (max−min)/mean: A3 0.8 %, A4 5.3 %, A2 0.5 %, A1 n/a (one valid).

## What each cell looked like (OBSERVED, windowed)

**A3 (32 B, q = 44), both attempts.**
- `snd_queuelen` (a count of **pbufs**, not segments **[Audit K2]**) sat at the limit of 44 in 75–77 % of samples (median 44). Inflight was
  1408 B = 44 × 32 B, while `snd_buf` stayed at 31360 B, i.e. 96 % of the 32 KiB byte
  buffer free.
- Every accepted write added exactly one pbuf (`win_pbuf_per_commit` 1.000; whole-run
  histogram 100 % "1"). Queued bytes per ~~queue entry~~ pbuf counted in `snd_queuelen` **[Audit K2]** were 32, and mean frames on
  `tap0` were 86 B (32 B payload + headers). Each write went out as its own segment
  (inferred from the mean frame size). Here pbufs and segments coincide; at 4096 B they
  do not.
- The application was blocked on a **current-queue-full** refusal (`tcp_out.c:336`) in
  61–66 % of samples, with ≥ 32 B of byte space in 100 % of those samples, and the
  live queue full in 100 % of them. It was never blocked on byte space (PEND_BYTES 0).
  There were no projected-queue refusals (`:625`) and none of the other refusal types.
  Refusals ran at ~105/s.
- `cwnd` ≈ 65.5 k and `snd_wnd` ≥ 64 k, against 1.4 k inflight, so the TCP windows
  were not binding.
- Goodput ≈ 1408 B per ~107 ms. Host→guest ping minimum was 101.2–101.9 ms.
  **[Audit K4]** This is arithmetic between host goodput and guest-observed inflight on
  windows whose alignment is not established. It shows consistency only, not direct
  evidence.

**A4 (32 B, q = 88).**
- ~~Queue~~ `snd_queuelen` (pbufs) **[Audit K2]** median 84–85, at its limit of 88 in 31–43 % of samples. Inflight median about
  2.7 kB (max 2816 = 88 × 32 B); `snd_buf` ≈ 30 kB free; one pbuf per write; 86-B
  frames.
- Queue-full blocking fell to 24–36 % of samples. In **64–76 %** of samples no write
  was pending, meaning the application was not blocked in lwIP.
- QEMU CPU median was 830 / 715 ms per second, against ~500–540 in A3. That is below
  the registered 900 ms/s screen. **[Audit K5]** The figure is summed over all QEMU
  threads per wall second. It rose with packet rate and stayed below one core-second
  per second, so it neither establishes nor excludes a CPU limit at Q = 88.

**A1/A2 (4096 B, q = 44/88), the three valid attempts (invalid A1_2 in brackets).**
- Byte-limited. Blocked on byte space in 82–84 % of samples [76 %], with
  `snd_buf == 0` in 96–98 % [91 %] of window samples. **[Audit K1]** That is, the
  available byte capacity was exhausted: the 32768-B send buffer was fully occupied, in
  every such sample by sent-but-unacknowledged data (`unsent` 0, inflight 32768). The
  application's write was pending on byte space in the 82–84 %.
  ~~Queue max~~ `snd_queuelen` max **[Audit K2]** 24–25 pbufs, far below either limit. Zero
  queue refusals. Byte-space waits included ~3000–3400 zero-length `tcp_write()` calls
  per run [2592]: the path that never appears as `ERR_MEM`.
- 1.66–1.75 pbufs per accepted write [1.85]; MSS-sized frames (~1415 B).
- Goodput ≈ 32768 B per ~106 ms, i.e. `TCP_SND_BUF`/RTT. **[Audit K4]** This is
  consistency arithmetic on unaligned windows; the direct evidence is the `snd_buf == 0`
  state.

Formal `mech_*` (reported, not reinterpreted): A3/A4 windows are **100 %
`app_limited`**, valid A1/A2 96–98 % `ack_pending`. The formal rule labels the queue-blocked
A3 sender as application-limited. `11` N20 is now observed, not only source-derived.
**[Audit K3]** Precisely: the formal rule's only criterion for `app_limited` is
`snd_buf > 0`, which shows available byte capacity, not a limitation in application
data supply.
- The samples classed `PEND_QFULL` (61–66 % in A3, 24–36 % in A4) are direct
  counterexamples: a write pending after a refusal at `tcp_out.c:336`, the live
  `snd_queuelen` at its limit and `snd_buf ≥ 32 B`, in 100 % of them.
- The `NO_PENDING` samples are not shown to be application-limited either.

## Predictions (registered before data)

- **P1** (A1 vs A2: little response, byte-limited, no queue refusals): consistent in
  the one valid pair (×0.997, 0 refusals, `snd_queuelen` max 25 pbufs **[Audit K2]**). Pair 2 is unavailable.
- **P2** (A3 queue pressure with byte space free): **observed** (above).
- **P3** (A4 fewer queue refusals, possibly higher goodput): **observed** in both
  pairs (−38 %/−42 % refusals; ×1.88/×1.80 goodput). Under A01, refusals are
  descriptive only.
- **P3′** (q = 88 may still bind): **partly**. The queue still reached its limit in
  31–43 % of A4 samples and produced refusals, but queue blocking is no longer the
  dominant state, and goodput rose by less than the 2× the cap would allow.
- **P4** (no allocation failures): **observed** (0 in every run).

## Conclusions, and their strength

- SUPPORTED (exploratory, n = 2 per small-write cell): with 32-B blocking writes under
  `TCP_NODELAY`, lwIP's pbuf queue-count limit (`TCP_SND_QUEUELEN` = 44) binds well
  before the byte buffer. Each write is one pbuf and one segment, and goodput
  corresponds to ~44 × 32 B per RTT. This is the documented lwIP property
  (`opt.h:1208`), observed here, not a new mechanism. **[Audit K4]**
  - Direct evidence: refusal counters at `tcp_out.c:336`, `PEND_QFULL` samples,
    `snd_queuelen` at its limit, pbufs per write.
  - "~44 × 32 B per RTT" is throughput-based inference on unaligned windows, not part
    of the direct evidence.
- SUPPORTED (exploratory): raising q to 88 raised small-write goodput by ×1.80–1.88 in
  both pairs and reduced queue-full blocking and refusals. The limitation was relaxed,
  not removed: the queue still bound intermittently. **[Audit K7]**
  - The goodput ratios are the observed effect of the Q change, and Q is confounded
    with the image build.
  - The fall in queue-full blocking is direct evidence that the limit was relaxed.
  - The magnitude is not attributed to queue relief alone. In A4 no write was pending
    in lwIP in 64–76 % of samples (a further, unidentified limit), and the shares are
    not decomposed.
- UNVERIFIED: what limits A4 for the 64–76 % of the time it is not blocked in lwIP.
  QEMU's CPU use rose to 715–830 ms/s, which is consistent with per-packet emulation
  cost (~780 writes/s, each a separate frame) beginning to bind, but guest CPU is not
  instrumented. **[Audit K5]** The CPU figure is not evidence of a CPU bottleneck; it
  is equally expected from the higher packet rate itself.
- NOT ESTABLISHED: the large-write control. It held in pair 1, but the registered rule
  needs both pairs, so the screen as a whole is INCONCLUSIVE rather than GO.

## What could not be established

- G3 in pair 2, and therefore the verdict beyond INCONCLUSIVE.
- Statistical confidence: 2 attempts per cell, and a 20 % screening convention.
- The Linux receiver's ACK behaviour for small segments. ACK frames per data frame on
  `tap0` were 0.56–0.83; no packet capture was available.
- Whether the effect holds at other RTTs, buffer sizes or write sizes (not tested by
  design).
- Diagnostic overhead as a separate arm (not measured; formal images are proven
  unaffected).

## Options (each needs a separate, recorded decision; none is taken here)

1. Accept INCONCLUSIVE as the pilot's outcome.
2. Authorize one replacement A1 attempt, with the VS Code server (and other
   non-essential host processes) stopped, then rerun the same analysis.
3. Propose a validation study. Under the registered rule this needs a GO, which this
   pilot did not reach.

## Later supplementary work (does not change this verdict)

A separately pre-registered supplement (`supplementary_4096/`, 2026-11-30) ran one
Q = 44 and one Q = 88 attempt at 4096 B with the VS Code server stopped. Both attempts
are INVALID under the unchanged gate, so its Q comparison is not evaluable. This file's
verdict and data are unchanged; see `supplementary_4096/analysis.md`.
