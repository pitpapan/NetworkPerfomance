# Beta claims register

Each main claim of `docs/tfg_beta/thesis_beta.md` with its evidence, kind and status.
Kinds: **M** = measurement, **S** = source deduction (code reading), **I** =
interpretation. Statuses: `VERIFIED` (directly established by the cited evidence),
`SUPPORTED` (consistent with all cited evidence, alternatives addressed, not directly
proven), `INCONCLUSIVE`, `REJECTED`. "Post-data" marks a quantity chosen after seeing the
data (`alpha_protocol.md` §9); it is descriptive, not registered.

Paths are relative to the repository root. `R/` = `docs/tfg_alpha/results/`,
`A/` = `docs/tfg_evidence/raw_logs/formal_alpha/attempts/`,
`E/` = `bsp/qemu-vexpress-a9/experiment/`, `L/` = `components/net/lwip/lwip-2.0.3/src/`.
C1–C26 keep their Alpha numbers; "rev." marks a claim whose wording or status changed in
the Beta revision. C27–C36 are new.

| # | Claim (as worded in the thesis) | Kind | Evidence | Status |
|---|---|---|---|---|
| C1 | All 114 registered slots were filled by 114 attempts: 94 VALID_NORMAL, 20 VALID_ANOMALOUS, 0 INVALID, no replacement | M | `E/formal_attempts.csv`, `E/results.csv`, `R/summary.json` | VERIFIED |
| C2 | Every accepted attempt has 57/57 host window rows, a guest span ≥ 59.0 s (60.08–66.24), trace counts equal to the firmware's, and zero qdisc drop/overlimit deltas | M | `E/results.csv`; `analyse_formal.py` assertions | VERIFIED |
| C3 | At each delay, doubling `TCP_SND_BUF` doubled goodput (L1/L0 1.997–1.999; L2/L1 1.989–2.002) | M | `R/cell_summary.csv` (P1-*), runs `A/fa_P1*` | VERIFIED |
| C4 rev. | Per run, goodput is 95.5–99.6 % of `TCP_SND_BUF·8/RTT_ping` at 50–200 ms (RTT = median of ping probes 2–10, post-data; the registered 10-probe average gives 1.06–1.12); the implied cycle exceeds the ping RTT by 1.7 ms (50 ms) and 1.2–1.9 ms (100–200 ms) as cell means, 0.8–2.4 ms per run, within about twice the combined resolution at 200 ms; at 500 ms the comparison is not resolvable | M | `R/results_tables.md` host-side and quantization tables; `R/summary.json` `main_grid_ratio_by_delay`, `main_grid_cycle_excess_ms_by_delay`; `ping_pre.txt` per attempt | VERIFIED (host-side quantities; post-data estimator) |
| C5 rev. | At 500 ms every per-second window row of all 30 runs is a whole multiple of `TCP_SND_BUF` and every window holds exactly 114 buffers; a 57-s window of 114 whole buffers is compatible with any mean cycle in 495.7–504.4 ms; equal runs and ratios above 1 are quantization, not absence of variation | M + S | `R/results_tables.md` quantization table; `R/summary.json` `whole_buffer_cells`; e.g. `A/fa_P1L2500_r1_a1/host_iperf.csv` | VERIFIED |
| C6 | "Bytes exhausted, all sent" in 94.8–99.7 % of main-grid window samples (cell means); "bytes exhausted, unsent queued" in none of 205 198 main-grid (none of 324 896) window samples, an observed zero at 20 ms | M | `R/results_tables.md` state table; traces `A/*/instr.trace` | VERIFIED (as sampled) |
| C7 | All 1891 trace samples with unsent data lie before the window (latest 1.50 s after the first sample); none in or after it | M | all 114 traces; `R/summary.json` | VERIFIED (as sampled) |
| C8 | `cwnd` never below `TCP_SND_BUF` and `snd_wnd` = 65535 in every main-grid window sample | M | `R/results_tables.md` sender-state table | VERIFIED (as sampled, 20 ms) |
| C9 | Sampled `snd_queuelen` max 12–31 pbufs of 44 (STOCK: 12 of 22); the queue limit was not observed at its cap | M | same table; `instr_dump.json` `snd_queuelen_max` | VERIFIED as sampled; "never refused" NOT claimed |
| C10 rev. | In the main grid the binding sender-side limit is the configured send-buffer byte capacity, held by in-flight data awaiting ACKs (not under-occupied, not occupied-but-unsent); host/emulator saturation not indicated (main grid: QEMU 55–455 ms per wall-clock s of transfer; run-delay ≤ 163 ms per 1-s interval) | I | C3, C4, C5, C6, C8, C9, C31; RFC 7323 §1 | SUPPORTED |
| C11 | The origin of the per-cycle excess over the ping RTT | I | C4; no aligned evidence; source does not narrow the candidates (C28: each new write starts in the application thread) | INCONCLUSIVE |
| C12 rev. | "Byte space free" at 50 ms is non-monotonic in buffer size (L1 lowest), as in the 20-ms pilot; candidates (buffer geometry, sampling phase) untested | M (+ I) | `R/cell_summary.csv`; `13_pilot_20ms.md` | VERIFIED (observation); cause INCONCLUSIVE |
| C13 rev. | Precision objective (95 % half-width ≤ 2 pp) met for "byte space free" and "bytes exhausted, all sent" in all 19 cells (max 0.79 pp); **not assessable** for "unsent queued" (every run 0; a degenerate zero-width interval is not zero uncertainty) | M | `R/cell_summary.csv` `*_precision_met`; `R/summary.json` `precision_objective_unsent` | VERIFIED |
| C14 rev. | At 0 ms, goodput (29.7–32.0 Mbit/s) does not increase with buffer; byte space free ~95 %; QEMU 0.93–0.96 CPU-s per wall-clock s of transfer in every run, no trend with buffer; 16 of 18 runs have a flagged interior N8 bin | M | `R/cell_summary.csv` PC-*; `R/results_tables.md` telemetry table; `hostmon.csv` per attempt | VERIFIED |
| C15 | At 0 ms the send buffer is not the binding limit | I | C14 | SUPPORTED |
| C16 | What limits the sender at 0 ms (emulated CPU, host scheduling, packet paths) | I | C14, C31 | INCONCLUSIVE |
| C17 rev. | Pinning control: no difference observed between STOCK and PINNED at 50 and 500 ms (−0.34 % at 50 ms; one low PINNED run, which also has the largest host-connection/guest-span difference, 2.55 s — not offered as its cause) | M | `R/cell_summary.csv` PN-*; `A/fa_PNPIN050_r6_a1` | VERIFIED as observed; equivalence NOT claimed |
| C18 rev. | The 4 VALID_ANOMALOUS flags at 500 ms are N8 trailing-bin artefacts (partial row after 60 s); the 16 at 0 ms each have at least one flagged interior bin (29 bins, 55.6–79.9 % of the run median), real dips whose cause is not identified; 8 further 0-ms flags are last-bin artefacts; host-telemetry co-occurrence does not attribute the dips (late monitor intervals overlap 25/37 flagged and 182/184 unflagged bins) | M | `R/run_table.csv` `n8_location`, `n8_bins_*`, `n8_interior_*`; `R/results_tables.md` N8 table (collector's own binning, `interval_gate.py`); `A/fa_P1L2500_r1_a1/host_iperf.csv` | VERIFIED (artefact; dips as observed); attribution to host stalls REJECTED; cause INCONCLUSIVE |
| C19 | `snd_buf > 0` ("byte space free") does not establish application limitation | M (exploratory) + S | `docs/tfg_alpha/queue_count_study/final_audit.md` §3 (N20/K3); raw at `2733eeb` (`origin/experiment/queue-count-pilot`); n = 2 per cell, verdict INCONCLUSIVE | SUPPORTED (direct counterexample, exploratory) |
| C20 rev. | On the blocking socket path a byte-space wait never yields `ERR_MEM` (the write is clipped to `snd_buf`; with no space a zero-length `tcp_write` returns `ERR_OK`); `ERR_MEM` arises from the pbuf queue (at or projected above `TCP_SND_QUEUELEN`) or a pbuf/segment allocation failure; `tcp_write` itself also returns `ERR_MEM` for `len > snd_buf`, not reached on this path; a blocking socket never returns `ERR_MEM` to the application | S (+ exploratory M) | `L/api/api_msg.c:1542–1556, 1591–1611`; `L/core/tcp_out.c:316–338, 504–629, 178` | VERIFIED (source) |
| C21 rev. | `tcp_poll` cannot sample an active bulk transfer (poll timer reset per ACK); `tcp_sent` would sample only at new-data ACKs, after the release of bytes, at a rate that follows throughput, and would have to wrap the netconn's own `sent_tcp` | S + M | `L/core/tcp_in.c:1203, 1248, 402`; `L/api/api_msg.c:463`; `01` F27–F28; `08` | VERIFIED |
| C22 rev. | Sampling cost: Phase 0 compared OFF with FULL at 20 ms at L0/50 ms (n = 5, one boot, 22-s runs): FULL-20 mean/median +0.77/+0.75 % vs OFF, paired −0.58…+3.78 % (median +0.34 %): no cost resolved, a cost of about 0.5 % not excluded; the "FULL below FLOOR ⇒ noise" argument is withdrawn; not measured at other cells or under the formal protocol | M (historical) | `R/phase0_sampler_cost.md`; `E/scripts/phase0_sampler_cost.py`; `raw_logs/p0c_g3{a,b}_*`; `12` P0-C-2/3 | SUPPORTED at L0/50 ms only; NOT MEASURED elsewhere |
| C23 | `TCP_SND_BUF = 65536` truncates to 0 in the u16 `snd_buf` | S | `01` F33 (`-Woverflow` text not archived, `11` N4) | VERIFIED (type chain) |
| C24 | 32768 is the largest value tested, not the largest feasible | — | design | narrowing statement |
| C25 rev. | Host and guest windows are not aligned and their relative rate is not measured; no joint-clock quantity is computed; in 67 of 96 delayed-cell attempts the stop was met last on the guest side, with host connection exceeding guest span by up to 2.55 s — consistent with, not a measurement of, a slower guest tick | S + M | `alpha_protocol.md` §5; `11` N23; `R/run_table.csv` `stop_met_last`, `host_conn_s`, `guest_span_s` | VERIFIED (as a limitation) |
| C26 | Practical sizing: goodput ≈ `TCP_SND_BUF/RTT` at 50–500 ms in this stack/testbed | I | C3, C4, C5, C10 | SUPPORTED, scope-limited (documented property, not a new result) |
| C27 | `TCP_SNDLOWAT` is evaluated on the write path (`do_writemore`, `sent_tcp`, `poll_tcp`) only to raise or clear select/poll writability events; it never decides how much is written or when a pending blocking write resumes | S | `L/api/api_msg.c:330–331, 357, 364–365, 1565–1569`; `lwipopts.h:395`; `08` | VERIFIED (source) |
| C28 | With core locking, the application thread runs the first `do_writemore` itself and then blocks on a semaphore; the rest of a write is continued by `sent_tcp`/`poll_tcp` inside `tcpip_thread`; the application thread is woken only when the whole write is queued | S | `L/api/api_msg.c:348–357, 307–315, 1672–1677`; `L/api/tcpip.c:333`; `L/core/tcp_in.c:402` | VERIFIED (source) |
| C29 | Byte capacity and pbuf-queue capacity are different resources; the sanity check `TCP_SND_QUEUELEN ≥ 2·⌊TCP_SND_BUF/MSS⌋` does not guarantee that bytes bind first; with 4096-B writes 12–13 pbufs (L0) and 24–31 (L2) were sampled; with 32-B writes the queue bound first | S + M | `L/core/init.c:301–308`; `L/core/tcp_out.c` phases 1–3; C9; C19 | SUPPORTED |
| C30 | The sampler, holding the core lock, never observes a state inside one stack operation (e.g. between an ACK's release of bytes and the sent-callback refill) | S | `L/api/tcpip.c:96–102`; `instr.c` lock discipline | VERIFIED (source) |
| C31 | Host telemetry over the transfer period, normalized by its wall-clock length: QEMU 0.05–0.46 CPU-s/s (main, pinning) and 0.93–0.96 (0 ms); at 0 ms the monitor loop ran late (11–18 late intervals, longest 4–5 s, 57–87 % of the transfer period), so raw rows are per-interval amounts (run-delay rows 578–796 ms over 2–5 s; normalized peak 179–380 ms/s) | M (VM accounting) | `R/results_tables.md` telemetry table; `R/summary.json` `host_telemetry`; `hostmon.csv` | VERIFIED (as accounted by the VM) |
| C32 | Late monitor intervals do not identify the cause of 0-ms dips or show whether the VM was descheduled; the lateness may be a consequence of the 0-ms load | I | C31, C18 | SUPPORTED (as a limitation) |
| C33 | The VM's `/proc/stat` CPU states summed to 52–59 % of 2 vCPU × wall time during 0-ms transfers vs 83–91 % with delay; reason not identified | M | `R/results_tables.md` telemetry table | VERIFIED (observation); reason INCONCLUSIVE |
| C34 | State fractions may be sensitive to the phase relation between the 20-ms grid and a cycle close to a multiple of it; not quantified (one-run illustration `fa_P1L2500_r1_a1`: free-space samples at offsets drifting 2 → 16–20 ticks mod 50) | I (+ M) | `A/fa_P1L2500_r1_a1/instr.trace` | INCONCLUSIVE (hypothesis, untested) |
| C35 | `alpha-1` connection identity rests on the host capture (dedicated receiver, one connection from the guest address); the guest-side cross-check exists only prospectively (`alpha-1.1`), fixture-tested, not live | S + test | `alpha_protocol.md` §9; `E/scripts/alpha_gates.py` `conn_check`; `tests/test_alpha.sh` §4b; `11` N13 | VERIFIED (as a statement of what was and was not checked) |
| C36 | The implied cycle `TCP_SND_BUF·8/goodput` as "one buffer per round trip": directly visible at 500 ms (whole-buffer rows), consistent but not shown at 50–200 ms (rows straddle second boundaries) | M + I | `R/results_tables.md` quantization table | VERIFIED at 500 ms; SUPPORTED at 50–200 ms |

## Claims narrowed or withdrawn

| Former wording (where) | Beta wording | Reason / record |
|---|---|---|
| "`mech_app_limited` = application-limited" (pre-Alpha) | "byte space free" | C19 |
| "the queue did not bind anywhere" (pre-Alpha) | "not observed at its cap in 20-ms samples" | C9 |
| "segment-pool usage recorded at every cell" (`08`) | not recorded at all | `instr.c` has no pool counter |
| "every run carries proof that the clock did not drift or stall" | guest-tick self-consistency only | C25 |
| "32768 = largest reachable point" | largest tested | C24 |
| "ERR_MEM on snd_buf/snd_queuelen exhaustion" (`08`) | byte waits never ERR_MEM on this path; queue or pool exhaustion does | C20; `05` rows 18, 26 |
| "SD = 0 at 500 ms" read as no variability (Alpha) | whole-buffer quantization, cycle 495.7–504.4 ms compatible | C5 |
| "goodput 96.8–100.4 % of `TCP_SND_BUF/RTT`" (Alpha §6.1, §8) | 95.5–99.6 % per run at 50–200 ms; 500 ms not resolvable | C4; `05` row 29 |
| "QEMU 0.93–1.79 CPU-s/s at 0 ms", falling with buffer size; "run-delay peaked at 578–796 ms per second" (Alpha §5.1, §5.4, §6.3) | 0.93–0.96 CPU-s per wall-clock s of transfer, no trend; 578–796 ms per 2–5-s interval | C14, C31; `05` row 21 |
| "the host monitor missed 11–18 of its 1-Hz samples"; dips "coincide with host-level stalls" (Alpha §5.1, C18) | 11–18 late intervals (nothing lost, resolution lost); co-occurrence non-discriminating; cause not identified | C18, C32; `05` row 22 |
| "Cost was not measured at the formal 20-ms interval" (Alpha §3.6, §7.2; STATUS) | measured historically at L0/50 ms, no effect resolved | C22; `05` row 23 |
| "FULL below FLOOR although FULL does more work: evidence of noise" (Alpha §3.6; `12` P0-C-2) | that ordering is what a cost predicts; argument withdrawn | C22; `05` row 20 |
| "[unsent precision] not established … no variance to measure"; generated `unsent_precision_met = yes` (Alpha §5.3, `R/cell_summary.csv`) | not assessable; zero variance ≠ zero uncertainty | C13; `05` row 24 |
| "the blocking write path never consults `TCP_SNDLOWAT`" (Alpha §2.2) | consulted only for select/poll events | C27; `05` row 25 |
| "`tcp_write()` returns ERR_MEM only when the pbuf queue … or an allocation fails" (Alpha §2.2) | also for `len > snd_buf`, unreachable on the clipped path | C20; `05` row 26 |
| `tcp_sent` "never observes the emptiest-buffer moment" (Alpha §3.3; `08`) | samples only at new-data ACKs, after the release of bytes; inter-ACK state never sampled | C21; `05` row 27 |
| "queue limit provisioned above what the byte buffer can fill; nullity derivable from source"; "~5.6 pbufs at baseline" (Alpha §4.2; `08`) | an expectation for this write pattern; 12–13 pbufs sampled at L0 | C29; `05` row 28 |
| "`TCP_SND_BUF` … the only sender-side capacity an application developer sets" (Alpha §4.1; `08`) | the probe of the registered design | `05` row 31 |
| "the time the blocked writer takes to be rescheduled" as a per-cycle candidate (Alpha §6.1) | not narrowed: each new write starts in the application thread (2–8 per buffer); only a pending write's remainder continues in `tcpip_thread` | C28; Beta review finding 2 |
| "To repeat the campaign from scratch, use a fresh clone"; "move builds aside" (Alpha `REPRODUCE.md`) | archived dataset closed; new dataset via `FX_DATASET` | `docs/tfg_beta/REPRODUCE.md`; `05` row 30 |

## Reviews

- **Alpha final evidence review (2026-11-30):** PASS WITH QUALIFICATION; eight wording and
  precision corrections (recorded in `docs/tfg_alpha/claims.md`).
- **Beta bounded final review (2026-11-30/12-01):** PASS WITH QUALIFICATION (evidence-auditor,
  read-only); 3 MAJOR and 9 MINOR findings, all corrected without new measurement; no
  classification affected. Details in `docs/tfg_beta/STATUS.md`.
