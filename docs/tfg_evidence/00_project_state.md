# 00 — Project State Snapshot

Snapshot date: 2026-09-29. This records the design **as it currently stands**, not the history of how it got here (see `02_experiment_history.md` for that).

## Beta revision — 2026-11-30 (supersedes the rows named below)

- **Draft:** `docs/tfg_beta/thesis_beta.md` (+ `thesis_beta.pdf`), provisional title
  "Instrumented Analysis of TCP Sender-Side Resource Limits in RT-Thread/lwIP under
  Controlled Network Delay" (not supervisor-approved). Status, review outcome and open
  decisions: `docs/tfg_beta/STATUS.md`; claims C1–C36: `docs/tfg_beta/claims.md`. The
  `docs/tfg_alpha/` draft is the historical Alpha record.
- **Data unchanged:** 114/114 `alpha-1` attempts, classifications as recorded.
- **Rows superseded below:** "Main finding" — goodput is 95.5–99.6 % of
  `TCP_SND_BUF/RTT_ping` per run at 50–200 ms, not resolvable at 500 ms (C4, C5);
  "0-ms platform cells" — "host stalls in all 18 runs" withdrawn: the monitor loop ran
  late, QEMU 0.93–0.96 CPU-s per wall-clock s of transfer, dips not attributed (C14, C18, C31–C33).
- **Protocol:** `alpha-1` dataset closed; new data only via `FX_DATASET` under
  `alpha-1.1` (adds a guest/host connection cross-check; `alpha_protocol.md` §9).
- **Queue-count study:** `experiment/queue-count-pilot` pushed to `origin` (`2733eeb`).

## Current state — 2026-11-30, branch `thesis/alpha`, protocol `alpha-1`

This block supersedes the rows of the 2026-09-29 table that are marked
**[STALE]** below. Rows not marked remain current.

| Item | Value | Status |
|---|---|---|
| Working branch | `thesis/alpha`, from local `clean-benchmark` `23e7c1f` (= `origin/clean-benchmark`) | VERIFIED |
| Formal protocol | `alpha-1` (`bsp/qemu-vexpress-a9/experiment/alpha_protocol.md`, machine-readable block at the end of `manifest.yaml`), prospective, recorded before any formal observation | DESIGN DECISION |
| Working scope | how configured send-buffer capacity and added delay affect receiver goodput, which sender states are observed, and which explanations are supported or unresolved; attribution may remain `INCONCLUSIVE` (`alpha_protocol.md` §1). No supervisor-approved title exists in the repository | DESIGN DECISION |
| Sampler | periodic RT-Thread soft timer (`applications/instr.c`), 20 ms set explicitly each boot (firmware default 100 ms), FULL tier; not `tcp_poll` (rejected, `08`) | VERIFIED (source) |
| State categories | `mech_app_limited` = byte space free (`snd_buf > 0`); `mech_unsent_pending` = bytes exhausted, unsent queued; `mech_ack_pending` = bytes exhausted, all buffered data sent. Byte space free is not proof of application limitation (`11` N20) | VERIFIED (source); interpretation narrowed |
| Primary goodput | host receiver bytes in `[3,60)` s × 8 / 57 s, exactly 57 aligned rows required, no fallback | DESIGN DECISION (alpha-1) |
| Coverage | N19 closed prospectively: guest span ≥ 59.0 s; dual-clock stop; 180 s watchdog | DESIGN DECISION (alpha-1) |
| Delay factor | legacy column `rtt_ms` = configured added one-way delay on the ACK path; 0 = no netem qdisc | DESIGN DECISION (naming) |
| Formal data | **campaign complete 2026-11-30**: 19 cells × 6 = 114/114 accepted (94 VALID_NORMAL, 20 VALID_ANOMALOUS, 0 INVALID). Status/results: `docs/tfg_alpha/STATUS.md`, `docs/tfg_alpha/results/`; claims with statuses: `docs/tfg_alpha/claims.md` | VERIFIED (ledger + collector rows) |
| Main finding (50–500 ms) | send-buffer byte capacity binding: "bytes exhausted, all sent" 94.8–99.7 % of samples, goodput ×2.00 per buffer doubling and 97–100 % of `TCP_SND_BUF/RTT`; cwnd/snd_wnd never below the buffer in samples | SUPPORTED (interpretation; measurements VERIFIED) |
| 0-ms platform cells | byte space free ~95 %, goodput ~30 Mbit/s not rising with buffer, host stalls in all 18 runs; limit not identified | INCONCLUSIVE (mechanism) |
| Closed exploratory study | queue-count study, verdict `INCONCLUSIVE`, supplement `INVALID`, copies in `docs/tfg_alpha/queue_count_study/` (source commit `2733eeb`, local branch only) | VERIFIED (files) |
| Ignored dependency | `iperf.c` reconstructable from `experiment/deps/` (patch + `check_deps.sh`, sha256-verified) | VERIFIED |
| `tap0` | present 2026-11-30 as a persistent tap owned by uid 1000 with 192.168.10.1/24 (B5 does not reproduce today; it recurs after a reboot) | OBSERVED 2026-11-30 |

| Item | Value | Status |
|---|---|---|
| Research question | Under controlled RTT, which sender-side mechanisms limit bulk TCP throughput in this RT-Thread/lwIP configuration: is the send buffer under-occupied, occupied but not transmitted, or transmitted but released more slowly than the configured delay implies? Multiple mechanisms may be active; no bottleneck migration is assumed, and its absence is a valid result. | DESIGN DECISION |
| Primary independent variable | RTT (50 / 100 / 200 / 500 ms), one-sided netem on `tap0` egress (delays returning ACKs in the adopted direction) | DESIGN DECISION |
| Secondary independent variable | `TCP_SND_BUF` — the only sender-side capacity the application can configure. `cwnd` and `snd_wnd` are runtime outcomes, observable but not settable. | DESIGN DECISION |
| Controls (pinned, not factors) | `TCP_SND_QUEUELEN` = 44, `MEMP_NUM_TCP_SEG` = 44, identical across all builds — the minimum required by the largest ladder point. Non-binding established analytically from the constraints (F32) and empirically from per-cell high-water marks. | DESIGN DECISION; pinned values **VERIFIED** (all three ladder points built and macro-dump-confirmed at 44/44, see `03_phase0_results.md` A8 and `raw_logs/build_L{0,1,2}.log`) |
| `TCP_SND_BUF` ladder | L0 = 8196, L1 = 16384, L2 = 32768, all at QUEUELEN/MEMP = 44/44. 65536 excluded (u16_t truncation, F33). | **VERIFIED** (all three built 2026-09-29, zero warnings, `iperf` linked once each; `32768` builds once `TCP_SND_QUEUELEN` is raised to 44 — it was only ever rejected at QUEUELEN=22, see `05_invalid_superseded_claims.md` #5) |
| Phase 1 matrix **[STALE 2026-11-30 — see current-state block]** | 3 configs × 4 RTT × n repetitions. Plus RTT≈0 across the ladder as platform characterization, reported separately. Plus a pinning control (stock 8196/22/40 vs pinned 8196/44/44) at two RTT points. 19 cells total, `reps=6` in every cell. **Zero formal runs executed.** | DESIGN DECISION. **Updated 2026-10-08**: `repetitions=6`, `run_duration_s=60`, `sampling_interval_ms=20`, `snd_buf_low_threshold=RETIRED`, and (as of the same day's discard-windowing integration) `discard_interval_s=3` are all FROZEN in `experiment/manifest.yaml`/`run_matrix.csv`. `discard_interval_s` is now fully wired: `collect_run_meta.sh` automatically invokes `compute_discard_windowed_mechfrac.py` on every formal call that supplies `--trace`, and the resulting `window_mech_*` fields (not the whole-run `instr_mech_*` fields) are the primary mechanism evidence — verified end to end against all 24 archived pilot attempts (exact match to `13_pilot_20ms.md`'s published `[3,60)` figures) and independently audited, PASS WITH QUALIFICATION. A real but out-of-scope gap remains open: no dedicated minimum-coverage gate exists for an unusually short post-discard window (`11` N19). Evidence-auditor reviewed, corrections applied — see `12_phase0_measurements.md`'s "Repetitions planning objective" section and its FROZEN update box, and `13_pilot_20ms.md` for the full record. The 20ms pilot evidence covers L0/L1/L2 at RTT=50ms and L2 at RTT=500ms; RTT=100/200ms (at any buffer level) and RTT=0/STOCK remain untested — a visible, non-blocking limitation, not a verified-everywhere claim. The 24 pilot measurements that informed this remain classified as Phase 0, not promoted into these formal repetitions. |
| System under test | RT-Thread 5.3.0 on QEMU `vexpress-a9`, lwIP 2.0.3, `bsp/qemu-vexpress-a9` | VERIFIED |
| RT-Thread version | 5.3.0 (`include/rtdef.h`: `RT_VERSION_MAJOR=5 MINOR=3 PATCH=0`; matches live boot banner) | VERIFIED |
| lwIP version | 2.0.3 (`rtconfig.h`: `RT_USING_LWIP203`; compiled objects under `components/net/lwip/lwip-2.0.3/`) | VERIFIED |
| QEMU target | `vexpress-a9`, TAP networking (`qemu-system-arm -M vexpress-a9 -net nic -net tap,ifname=tap0,...`) | VERIFIED |
| Host/tap0 IP | 192.168.10.1/24 | VERIFIED |
| RT-Thread IP | 192.168.10.2/24, static, DHCP disabled (`rtconfig.h:293-294`, `# CONFIG_RT_LWIP_DHCP is not set`) | VERIFIED |
| Final intended bulk-data direction | **RT-Thread → Ubuntu** (RT-Thread = netutils-iperf client/sender, Ubuntu = GNU iperf 2.1.9 server/receiver) | DESIGN DECISION |
| Rationale for direction | `TCP_SND_BUF`/`TCP_SND_QUEUELEN`/`MEMP_NUM_TCP_SEG` are sender-side resources; RT-Thread must be the sender to make this a sender-resource experiment | DESIGN DECISION |
| Benchmark tool | RT-Thread `netutils` `iperf` (commit `b77ba3f80f7ab48f7ec22685d495daa7bbffeb44`, `packages/netutils-latest/iperf/iperf.c`) talking iperf2-compatible raw-stream protocol to GNU `iperf` 2.1.9 on the host — **not** iperf3, **not** lwIP's own `lwiperf` | VERIFIED |
| Stock (shipped) TCP config | `TCP_MSS=1460`, `TCP_SND_BUF=8196`, `TCP_SND_QUEUELEN=22`, `MEMP_NUM_TCP_SEG=40`, `TCP_WND=2048` — the unpinned configuration, retained **only** as the `STOCK` arm of the pinning control. It is no longer the Phase 1 baseline; that is `L0` = 8196/44/44. | VERIFIED (`bsp/qemu-vexpress-a9/rtconfig.h:305-308`, confirmed by preprocessor macro dump; rebuilt and archived as `raw_logs/build_STOCK.log` / `macro_dump_STOCK.txt`) |
| `TCP_SNDLOWAT` coupling | `TCP_SNDLOWAT = TCP_SND_BUF/2` (`lwipopts.h:395`) moves with the ladder: 4098 / 8192 / 16384. **Not operative in this experiment**: all three runtime references (`api_msg.c:330, 364, 1565`) only drive `API_EVENT(… NETCONN_EVT_SENDPLUS/SENDMINUS …)`, i.e. `select()`/`poll()` writability. The blocking write path is gated by `tcp_write()` returning `ERR_MEM`, not by `TCP_SNDLOWAT`, and netutils-iperf never calls `select()`. | VERIFIED (exhaustive trace of every reference in the compiled sources, 2026-09-29) |
| `TCP_SND_BUF` ceiling | Hard ceiling ≈64 KB: 65536 truncates to 0 in the `u16_t` `pcb->snd_buf` (F33), and `LWIP_WND_SCALE=0` (F06) caps `snd_wnd` at 65535 regardless of what the peer advertises. `17519` (the old arithmetic ceiling at `TCP_SND_QUEUELEN=22`) is superseded by pinning at 44. | VERIFIED (type chain + F06/F07) |
| `TCP_SND_BUF=65536` | Compiles (no `#error`), but GCC emits `-Woverflow`: value truncates to runtime `0` in `pcb->snd_buf` (`u16_t`) — **excluded from the ladder**, not a candidate point | VERIFIED (type chain + build success) / SESSION-DERIVED — NOT YET ARCHIVED (the exact warning text was only observed in conversation output, never redirected to a saved log) |
| Phase 0 structure | P0-A: source/config verification (largely done). P0-B: instrumentation build/verify (done this session). P0-C: preliminary/pilot throughput runs (partial, ad hoc, pre-dates the frozen instrumentation) | DESIGN DECISION / TO VERIFY which sub-phase labels were ever formally assigned before this session — no prior doc used "P0-A/B/C" labels explicitly; this mapping is inferred from work content, not from an explicit phase plan found in the repo |
| Superseded matrix (do not reinstate) | The former 6-config × 4 RTT × 5 rep = 120-run matrix (BASE, B1, C1=8196/30/40, C2=8196/40/40, D1=8196/22/60, D2=8196/22/80). The C and D arms treated `TCP_SND_QUEUELEN` and `MEMP_NUM_TCP_SEG` as experimental factors; they are now pinned controls, and their non-binding is established by the constraint derivation plus per-cell high-water marks instead. See `08_design_rationale.md`. | SUPERSEDED |
| Instrumentation architecture **[STALE 2026-11-30 — see current-state block]** | Boot banner (`INIT_APP_EXPORT`) + PCB access via 3-level fd translation (`fd_get`→`vnode->data`→`sal_get_socket`→`user_data`→`lwip_get_tcp_pcb`, new minimal accessor in `sockets.c`) + `tcp_poll`-chained sampler (does NOT replace lwIP's own `poll_tcp`) + fixed-width accumulators + `instr_reset`/`instr_dump` msh commands, JSON split across 5 `rt_kprintf()` calls to fit `RT_CONSOLEBUF_SIZE=256` | VERIFIED (built, linked, boot-tested; see `01_verified_facts.md` and `03_phase0_results.md`) |
| **Known limitation of the sampler** **[STALE 2026-11-30 — see current-state block]** | `tcp_poll`'s countdown (`pcb->polltmr`) resets to 0 on every processed ACK (`tcp_in.c:1203`). During a continuous, actively-ACKed bulk transfer, the poll callback essentially never fires. Empirically confirmed: 30 s live transfer → `sample_count=0`. | VERIFIED |
| Current Git HEAD **[STALE 2026-11-30 — see current-state block]** | `fc586d5` "adding new shit before P0C", on branch `clean-benchmark`, parent `2663d80` "initial condition". **This commit was not made visibly within this session's tool calls** — it consolidates the `TCP_SND_QUEUELEN` decoupling, `IPERF_THREAD_STACK_SIZE=2048` fix, and Kconfig addition that earlier parts of this session made as uncommitted edits. | VERIFIED (commit exists, contents confirmed by `git show`) / open question: who/when it was committed is SESSION-DERIVED speculation only |
| Modified (uncommitted) files right now **[STALE 2026-11-30 — see current-state block]** | `components/net/lwip/lwip-2.0.3/src/api/sockets.c` (+21), `components/net/lwip/lwip-2.0.3/src/include/lwip/sockets.h` (+2) — the `lwip_get_tcp_pcb()` accessor | VERIFIED (`git status`/`git diff --stat`, checked fresh this task) |
| Untracked files right now **[STALE 2026-11-30 — see current-state block]** | `bsp/qemu-vexpress-a9/applications/instr.c` (350 lines), `bsp/qemu-vexpress-a9/applications/instr.h` (13 lines) | VERIFIED |
| `tcp.c` (lwIP core) | Confirmed byte-identical to HEAD — a temporary debug line used to diagnose the `polltmr` behaviour was added and then fully reverted; `git diff` on this file is empty | VERIFIED |
| Current stage of work **[STALE 2026-11-30 — see current-state block]** | Instrumentation (Task: "Build and verify the instrumentation only") complete and verified; **no formal Phase 1 run has been executed**; this archival task is now consolidating the session before a new session begins thesis writing | VERIFIED |
