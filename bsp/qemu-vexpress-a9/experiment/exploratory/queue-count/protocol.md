# Exploratory pilot — lwIP pbuf queue-count limit vs. application write size

> **Amended — protocol version v1 + A01 + A02.** `protocol_amendment_01.md` (2026-11-27,
> made before any pilot measurement) replaces criterion **G2** in §10 and the last sentence
> of **P3′** in §11. `protocol_amendment_02.md` (2026-11-27, after the smoke run, before
> any real attempt) replaces the §7 stop rule with a dual-clock stop. Where they conflict,
> the amendments govern. Everything below this notice is the v1 text exactly as committed
> in `63d5d17`.

**Status: EXPLORATORY feasibility pilot.** Not an approved change to the TFG
research question or to the formal Phase 1 protocol. `experiment/manifest.yaml`,
`experiment/run_matrix.csv`, the Phase 0 archive, `set_config.sh` presets and every
formal conclusion are untouched. Nothing produced here may be promoted into Phase 1
evidence or into a thesis claim without a separate, explicitly recorded decision.

This file is the pre-registration. It was committed **before any pilot measurement**;
everything after "Results" lives in `analysis.md`, not here.

## 1. Provenance

| Item | Value |
|---|---|
| Authorizing plan | `bsp/qemu-vexpress-a9/CLAUDE_QUEUE_LIMIT_PILOT_PLAN.md` (user-provided) |
| Base commit | `23e7c1fb66f1a29ccde7e99e6267d08e6dc118f3` (= `clean-benchmark` at start; branch `experiment/queue-count-pilot` created from it with a clean tree) |
| Pre-registration commit | the commit that adds this file (see `git log -- protocol.md`) |
| Raw evidence | `docs/tfg_evidence/raw_logs/queue_count_pilot/` (`builds/`, `boot_checks/`, `attempts/<run_id>/`) |
| Derived outputs | `results.csv`, `processed/`, `analysis.md` in this directory |

## 2. Question, and what kind of claim each statement is

Can a small application write size make lwIP's **pbuf queue-count** limit
(`TCP_SND_QUEUELEN`, counted in pbufs on `unsent`+`unacked`) bind before the **byte**
send-buffer limit (`TCP_SND_BUF`), and does raising `TCP_SND_QUEUELEN` remove that
limitation?

Labels used below and in `analysis.md`:
- **SOURCE** — established by reading the compiled source (file:line given);
- **PREDICTION** — registered here before data;
- **OBSERVED** — read from a raw artefact of this pilot;
- **UNVERIFIED** — an explanation not established by this pilot.

This is a **known** lwIP property: `opt.h:1208` documents `TCP_SND_QUEUELEN` as
"TCP sender buffer space (pbufs)". Observing it would not be a new TCP mechanism; at
most it would show that, in this configuration, a workload change moves the binding
constraint from bytes to queue entries.

### Relationship to the formal design

`08_design_rationale.md` pins `TCP_SND_QUEUELEN`/`MEMP_NUM_TCP_SEG` at 44/44 and fixes
the write size at 4096 B. Its argument that the queue cannot bind is explicitly made
"under full-MSS segmentation". This pilot probes that premise with sub-MSS writes only.
It does not reintroduce queue/segment arms into the formal matrix, and a positive
result here would not by itself change the formal design.

Context (SOURCE): lwIP's own default is `TCP_SND_QUEUELEN = (4*TCP_SND_BUF + MSS-1)/MSS`
(`opt.h:1212`, = 90 at 32768/1460) and the port's fallback is `4*TCP_SND_BUF/TCP_MSS`
(`lwipopts.h:389`, = 89). The formal pin of 44 is the minimum the sanity rule allows
(`init.c:307`); q = 88 is close to the stack's default.

## 3. Source-established mechanisms (SOURCE)

All references are to `components/net/lwip/lwip-2.0.3/src/` unless stated; line numbers
are identical in the hooked and unmodified files (hooks are same-line, §6).

1. `tcp_write_checks()` returns `ERR_OK` for `len == 0` **before** any capacity check
   (`core/tcp_out.c:316-317`); refuses `len > snd_buf` with `ERR_MEM` (`:321-325`); refuses
   when the **current** queue is full, `snd_queuelen >= TCP_SND_QUEUELEN` (`:333-338`).
2. In `tcp_write()`, phase 2 appends a new pbuf to the last unsent segment
   (`queuelen += pbuf_clen(concat_p)`, `:517`); phase 3 creates new segments
   (`queuelen += pbuf_clen(p)`, `:616`) and refuses when the **projected** queue would
   exceed the limit, `queuelen > TCP_SND_QUEUELEN` (`:621-625`) — reachable only after
   check 1 passed, i.e. with current occupancy below the limit. The pcb is only
   committed at `:741-743`.
3. Oversized pbufs (whose tail later writes can fill without a new pbuf, phase 1) are
   allocated only if `TCP_WRITE_FLAG_MORE` is set, or if Nagle is enabled and data is
   outstanding (`tcp_pbuf_prealloc()`, `:259-265`). With `TF_NODELAY` set, only `MORE`
   triggers it.
4. `lwip_send()` always uses `NETCONN_COPY` and sets `NETCONN_MORE` only for `MSG_MORE`
   (`api/sockets.c:999-1003`); netutils-iperf passes `flags = 0`.
5. `lwip_netconn_do_writemore()` clips a blocking write to `tcp_sndbuf()` — possibly to
   **0 bytes** — and sets `TCP_WRITE_FLAG_MORE` when it clips (`api/api_msg.c:1542-1553`).
   A 0-byte `tcp_write()` returns `ERR_OK` (item 1), so a byte-space wait **never appears
   as `ERR_MEM`**; the write stays in `NETCONN_WRITE` and is resumed by `sent_tcp()`
   (`:357`) or `poll_tcp()` (`:315`) (`:1573-1581`, `:1635-1638`). An `ERR_MEM` from
   `tcp_write()` likewise leaves the write pending (`:1591-1611`).
6. `snd_queuelen` is decremented per ACKed segment (`core/tcp_in.c:1184`, `:1239`)
   before `snd_buf += recv_acked` (`:1248`), and `TCP_EVENT_SENT` (→ `sent_tcp` →
   `do_writemore`) runs in the same core-locked input processing (`:402`).
7. PBUF_RAM pbufs come from `mem_malloc()` → `rt_malloc()` (`components/net/lwip/port/
   sys_arch.c:579`); segment descriptors from the `MEMP_TCP_SEG` pool
   (`tcp_create_segment()`, `core/tcp_out.c:178`).
8. TCP_NODELAY: `iperf_client()` already calls `setsockopt(IPPROTO_TCP, TCP_NODELAY, 1)`
   in the **formal** firmware too (return value unchecked), via `sal_setsockopt()` →
   `lwip_setsockopt_impl()` → `tcp_nagle_disable()` (`api/sockets.c:2516-2518`). The
   pilot does not change this behaviour; it checks the return value and the live
   `TF_NODELAY` flag.

Consequence (SOURCE, a derivation, not a measurement): with `TF_NODELAY` and no
`MORE`, a 32-B write that is not absorbed into an oversized tail adds at least one pbuf
to the queue; oversize appears only after a byte clip. Whether each 32-B write is in
fact exactly one pbuf, and whether segments leave as 32-B segments, is left to
observation (§9 metrics `win_pbuf_per_commit`, `queued_bytes_per_queue_entry_median`,
`tap0_rx_mean_frame_bytes`). No throughput value is predicted from `44 × 32 B / RTT`.

## 4. Fixed conditions

RT-Thread 5.3.0 sender → Ubuntu receiver (GNU iperf 2.1.9, `iperf -s -p 5001 -i 1`,
with `-y C` so the per-second report is machine-readable); QEMU `vexpress-a9`, TAP
`tap0`; lwIP 2.0.3; `TCP_MSS=1460`; `TCP_SND_BUF=32768`; `MEMP_NUM_TCP_SEG=96`;
`TCP_WND=2048`; one-sided host egress netem `delay 100ms` on `tap0`, set only via
`sudo -n /usr/local/sbin/tfg-set-netem 100` and verified before and after every attempt;
no loss, jitter or rate shaping; blocking `send()`; `TCP_NODELAY=1`; sampler soft timer
at 20 ms, tier FULL; 60 s transfer; first 3 s discarded.
`LWIP_DISABLE_TCP_SANITY_CHECKS` is not set; all sanity rules hold (recorded per build
in `raw_logs/queue_count_pilot/builds/<id>/macro_check.txt`).

## 5. Matrix, images and schedule

| Cell | Write (B) | `TCP_SND_QUEUELEN` | Image sha256 (`images/<id>.elf`, gitignored) |
|---|---|---|---|
| A1 | 4096 | 44 | `3b65d369052dc8e56d0d0201dc7df55a6ed07ee7a1f0f57843ff24591915dca3` |
| A2 | 4096 | 88 | `f68026a3708aef3923e8aa65310f27c2df007b81b28d49d01c3d3c7429e47298` |
| A3 | 32   | 44 | `46ff4929bc788c81a2c39254e6e2186aba0a4d2b7a40f7ca44ca3b3e7ad74a87` |
| A4 | 32   | 88 | `09a1cb647c4e4c048f64294d2945d86fcc98a92b86dfbf3956d1decf3a66f27e` |

Write size and queue length are compile-time (`TFG_QPILOT_WRITE_BYTES`,
`RT_LWIP_TCP_SND_QUEUELEN`), so each image's boot banner proves both; the cost is one
image per cell (build-to-build layout differences are confounded with cell — see §11).
`INSTR_APP_WRITE_BYTES` is set to the cell's write size in each image so the formal
`snd_buf_ge_write_count`/`app_write_bytes` never compare a 32-B run against 4096.

Order (`schedule.csv`, fixed now): smoke `qpilot_smoke_A3`, then
`A1_1, A2_1, A3_1, A4_1, A4_2, A3_2, A2_2, A1_2` (ABCD–DCBA counterbalancing against
slow drift; pair *k* = the *k*-th attempt of each cell). One fresh QEMU boot per
attempt.

## 6. Diagnostics added (exact changes)

All gated by `TFG_QPILOT_DIAG`, defined only inside a marked block that
`scripts/build_image.sh` appends to `rtconfig.h` for one build and removes again.

| File | Change |
|---|---|
| `components/net/lwip/port/qpilot_hooks.h` (new) | hook interface; every hook is `((void)0)` with the gate off |
| `components/net/lwip/port/lwipopts.h` | `#include "qpilot_hooks.h"` at the very end |
| `core/tcp_out.c` | 13 hooks, each written on an existing line (no line added): `QPD_CS_MEMP` :180, `QPD_CS_HDR` :202, `QPD_TW_STATE` :315, `QPD_TW_BYTES` :324, `QPD_TW_QFULL` :336, `QPD_TW_ALLOC` :508/:530/:574/:591/:610, `QPD_TW_QPROJ` :625, `QPD_TW_SEGFAIL` :629, `QPD_TW_COMMIT` :743 |
| `api/api_msg.c` | 4 same-line hooks: `QPD_WM_ATTEMPT` :1542, `QPD_WM_TCPWRITE` :1556, `QPD_WM_DONE` :1619, `QPD_WRITE_BEGIN` :1664 |
| `bsp/.../applications/instr.c` | gated: reset, attach/detach target (inside the existing core-lock sections), sampler capture under the lock and accumulate after unlock (existing lock discipline unchanged) |
| `bsp/.../applications/qpilot/` (new) | implementation + SConscript with `depend=['TFG_QPILOT_DIAG']` — formal builds neither compile nor link it |
| `packages/netutils-latest/iperf/iperf.c` (gitignored) | gated: client `send()` size = `TFG_QPILOT_WRITE_BYTES`; `setsockopt(TCP_NODELAY)` result recorded. Tracked patches in `patches/`; `build_image.sh` applies them for the build and restores the pre-pilot file (sha256 `0f978aaa…`, the 3 instr hooks of N5) afterwards |

Same-line rule: `LWIP_ASSERT` expands to `sys_arch_assert(__FILE__, __LINE__)`
(`port/arch/cc.h:108`), so a new line would change formal object code.

**Gate-off identity (OBSERVED, `raw_logs/queue_count_pilot/gate_off_identity.txt`):**
with every change in place and the gate off, the formal L2 image is byte-identical to
the pre-change image (`rtthread.bin` sha256 `f9529d8e…`, 190/190 stripped objects).

What is counted (target connection only; hooks run under the core lock, never print):

| Category (plan item) | Where | Counter(s) |
|---|---|---|
| 1. blocked write, no / too little byte space | `do_writemore` clip | `wm_avail_zero`, `wm_avail_partial`, `wm_zero_len_ok`, `tw_commit_zero_len` |
| 2. current queue full | `tcp_write_checks` :336 | `tw_qfull` (+ last-event snapshot) |
| 3. projected queue over limit, current below | `tcp_write` :625 | `tw_qproj` (+ last-event snapshot of current and projected) |
| 4. pbuf alloc / segment-pool failure | :508/:530/:574/:591/:610; :629, :180, :202 | `alloc_*`, `tw_segfail`, `cs_memp_seg`, `cs_hdr` |
| 5. no pending write / unknown | sampler class | `s_no_pending`, `s_pend_unknown` |
| segmentation evidence | `tcp_write` commit :743 | pbufs added per accepted write (`tw_pbuf_hist`), `wr_len_min/max` (actual write size at the netconn layer) |

Per-sample class (mutually exclusive, exhaustive; sum = sample count):
`NO_PENDING`, `PEND_BYTES` (reason bytes and live `snd_buf == 0`), `PEND_QFULL`,
`PEND_QPROJ`, `PEND_ALLOC`, `PEND_UNKNOWN` (no reason, or bytes-reason with live
`snd_buf > 0`). **Reason lifetime:** set by the attempt that leaves a write pending,
overwritten by the next attempt on it (every ACK that frees space re-runs it inside
the same locked section, SOURCE item 6), cleared by progress and by completion; only
reported while a write is pending. A per-sample ring (same index and tick as the
formal trace) stores the class and the per-interval event deltas, so events can be
windowed exactly like the formal trace. Diagnostics are reported by `qdiag_dump` /
`qdiag_trace` under the same `run_id`, separately from the formal `mech_*`.

Synthetic check: `qdiag_selftest` drives every hook through a scripted sequence on a
fake pcb (plus a non-target pcb that must be ignored), checks 56 expectations
(counters, classes, deltas, reset), prints its dumps, and `parse_console.py`
re-verifies those dumps host-side. Passed on all four images (OBSERVED,
`raw_logs/queue_count_pilot/boot_checks/`), and is re-run on every attempt's boot.

## 7. Procedure per attempt (`scripts/run_attempt.sh`)

preflight → netem verified (wrapper only) → boot image (console captured by
`tmux pipe-pane` from before QEMU starts) → host→guest `ping` ×10 (measured RTT) →
`qdiag_cfg`, `qdiag_selftest` (must PASS) → `instr_tier full`, `instr_interval 20`,
`instr_reset <run_id>` → host `iperf -s` + `hostmon.py` → qdisc / `tap0` counters /
host load snapshot → **`iperf -c` (attempt starts)** → stop when the host CSV shows the
59–60 s row → disconnect → qdisc / `tap0` counters → `instr_dump`, 3 s, `instr_dump`
(detach check), `qdiag_dump`, `instr_trace 1`, `qdiag_trace 1` → QEMU quit → parse.
Nothing else runs on the host during the transfer.

## 8. Validity (`scripts/gate_attempt.py`)

Formal criteria, as in `collect_run_meta.sh` (re-implemented only because that script
writes the formal `results.csv`; `interval_gate.py` and
`compute_discard_windowed_mechfrac.py` are called unmodified): run_id match,
`sample_count > 0`, bounds, `stale_count == 0`, drift ≤ 0.5 % and `gap_max ≤ 2×`,
complete trace and non-empty `[3,60)` window, N8 (`discard 3, bin 5, band 0.80,
allow 0`; collapse pattern or zero median → `VALID_ANOMALOUS`, other INSUFFICIENT →
`INVALID`), netem `delay 100ms` before and after, no qdisc drops/overlimits, no
abnormal termination, boot banner matches the cell.

Pilot additions: guest sample span ≥ **59.0 s** (N19; a pilot-only tolerance, not a
formal N19 decision); host connection duration ≥ 59.0 s and exactly one connection;
self-test PASS on that boot; image sha256 = build record; `setsockopt(TCP_NODELAY)`
returned 0 and `TF_NODELAY` set on every sample; actual write size at the netconn
layer = the cell's; diagnostic sample count = formal sample count, ring aligned, traces
join on (n, tick); detach stops the sampler.

**Attempt accounting.** An attempt starts when `iperf -c` is typed. A failure before
that is `ABORTED_PREMEASUREMENT`: recorded, and the slot may be re-run once under the
run_id with suffix `b`. Any failure after it consumes the slot; it stays in
`results.csv` as `INVALID` and is not replaced. No run_id is ever reused. The smoke
run (`qpilot_smoke_A3`) is excluded from every statistic; it may only lead to tooling
fixes (logged), never to parameter changes. No further attempts without a separate
decision.

## 9. Metrics (per attempt, `[3,60)` window; `scripts/analyse.py`)

Host: mean per-second throughput, CV. Guest (formal trace): `snd_buf` distribution
and fraction ≥ one write, `snd_queuelen` max/median/p95 and fraction at the limit,
inflight, `cwnd`, `snd_wnd`, unsent; queued bytes per queue entry. Diagnostics (joined
ring): class fractions, queue-pending samples with `snd_buf ≥` one write, windowed
event counts and rates (byte waits, queue-full, projected, alloc), pbufs per accepted
write. Whole-run dump counters. Formal windowed `mech_*` (reported, not reinterpreted).
`tap0` frame counts and mean frame size; ACK frames per data frame; qdisc counters;
ping RTT; `hostmon` (QEMU CPU ms/s, run-delay p95, load, idle).

## 10. Decision rule (registered; thresholds in `analyse.py` `TH`)

Only `VALID_*` real attempts are used. Pair *k* = attempt *k* of each cell.

- **G1** (A3 queue-limited while bytes remain), both A3 attempts: windowed queue
  refusals > 0, queue-pending samples ≥ 0.50 of the window, of those ≥ 0.95 with live
  `snd_buf ≥ 32 B`, and `PEND_BYTES` ≤ 0.05.
- **G2** (A4 fewer failures and faster), both pairs: windowed queue refusals
  A4 < A3, and windowed throughput A4/A3 ≥ 1.20.
- **G3** (4096-B control: no comparable queue effect), both pairs: |A2/A1 − 1| ≤ 0.20
  and queue-pending samples ≤ 0.05 in A1 and A2.
- **G4** (no measured competing cause), every A3/A4 attempt: no alloc failures, no
  drops (qdisc, `tap0`), `nrtx_max == 0`, not N8-anomalous, median QEMU CPU < 900 ms/s,
  host telemetry present, and in ≥ 0.95 of queue-pending samples
  `inflight ≤ min(cwnd, snd_wnd) − MSS`.
- **STOP** if any: **S1** limit not active (every valid A3 attempt has no refusals or
  < 0.05 queue-pending samples); **S2** no repeatable q effect (both pairs evaluable and
  at least one A4/A3 < 1.20); **S3** saturation or path problem (CPU flag, drops or N8
  anomaly in A3/A4); **S4** ambiguous/inconsistent (A3→A4 changes in opposite
  directions between pairs, `PEND_UNKNOWN` > 0.05, or < 0.95 of `PEND_QFULL` samples
  with a full live queue).
- **Verdict:** STOP if any S; otherwise GO if G1–G4 all hold and are evaluable;
  otherwise INCONCLUSIVE. If no valid real attempt exists at all, the rule is not
  evaluated (`NOT_EVALUATED`). The 20 % threshold is a screening convention, not a
  statistical test. GO would only justify *proposing* a separate validation study; it
  does not launch one.

## 11. Advance predictions (PREDICTION)

- **P1** A1 vs A2: little response. 4096-B writes byte-limited (`PEND_BYTES` dominant,
  `snd_buf` mostly 0); queue occupancy below 44 (the formal L2 pilot's high-water was
  30–31, `11_open_problems.md` A3); no queue refusals; |Δ throughput| ≤ 20 %.
- **P2** A3: queue pressure — `PEND_QFULL` dominant, with most of the 32 KiB byte
  buffer free.
- **P3** (plan's hypothesis) A4: fewer queue refusals and possibly higher throughput.
- **P3′** (coordinator's caveat, registered now, does not replace P3): 88 × 32 B ≈
  2.8 KB is still far below `TCP_SND_BUF`, so if one write ≈ one pbuf the queue stays
  the binding limit at q = 88 (cap raised, not removed). Throughput could then rise
  while refusal counts do **not** fall (more writes per second, same refusals per ACK);
  G2 would fail and the rule would give INCONCLUSIVE, not GO. This is stated before
  data and will not be used to reinterpret G2 afterwards.
- **P4** No pbuf/segment allocation failures (heap allocator; 96 segment descriptors
  > 88 queue entries).
- No exact throughput prediction for any cell.

## 12. Known limitations

- Two attempts per cell; screening only, no inference about variance.
- Cross-write-size comparison (A1/A2 vs A3/A4) is descriptive only: packet rate, CPU
  cost and the Linux receiver's delayed-ACK behaviour for small segments differ; the
  latter is not measured (no packet capture: no `CAP_NET_RAW` without interactive
  sudo). Segmentation evidence is guest-side counters plus `tap0` frame counters.
- One image per cell: compile-time configuration is confounded with build layout
  (identical source tree, verified configuration, not separable further here).
- Class and reason are sampled every 20 ms; events are counted exactly but only
  windowed at sample resolution.
- Diagnostic overhead was not measured as a separate arm (no budget within 4×2 + 1).
  The hooks only add counter updates on the lwIP write path; the existing
  `instr_tier off/full` comparison or a gate-off/gate-on image pair could measure it.
  What is proven instead is that formal images are unaffected (§6).
- The formal `mech_*` rule classifies any sample with `snd_buf > 0` as
  `app_limited`; queue-limited samples with free bytes fall into that bucket
  (SOURCE, `applications/instr.c` classification). The pilot reports both.
- Host is a 2-vCPU VirtualBox VM (N11/N12); B1-type stalls are screened by N8 and
  `hostmon`, not excluded by design.
- `tap0` must be created by the user with interactive sudo (B5); the pilot never
  escalates privileges.
