> **Superseded (2026-11-30):** this is the historical Alpha version. The current draft and its register, status and reproduction notes are in `docs/tfg_beta/` (`STATUS.md` first); corrections are listed in `docs/tfg_beta/claims.md` and `docs/tfg_evidence/05_invalid_superseded_claims.md` rows 20–31.

# Alpha claims register

Each main claim of `thesis_alpha.md` with its evidence, its kind and its status.
Kinds: **M** = measurement, **S** = source deduction (code reading), **I** =
interpretation. Statuses: `VERIFIED` (directly established by the cited
evidence), `SUPPORTED` (consistent with all cited evidence, alternatives
addressed, not directly proven), `INCONCLUSIVE`, `REJECTED`.

Paths are relative to the repository root. `R/` = `docs/tfg_alpha/results/`,
`A/` = `docs/tfg_evidence/raw_logs/formal_alpha/attempts/`,
`E/` = `bsp/qemu-vexpress-a9/experiment/`.

| # | Claim (as worded in the thesis) | Kind | Evidence | Status |
|---|---|---|---|---|
| C1 | All 114 registered slots were filled by 114 attempts: 94 VALID_NORMAL, 20 VALID_ANOMALOUS, 0 INVALID, no replacement | M | `E/formal_attempts.csv`, `E/results.csv`, `R/summary.json` | VERIFIED |
| C2 | Every accepted attempt has 57/57 host window rows, a guest span ≥ 59.0 s (60.08–66.24), trace counts equal to the firmware's, and zero qdisc drop/overlimit deltas | M | `E/results.csv` (alpha columns); `analyse_formal.py` assertion | VERIFIED |
| C3 | At each delay, doubling `TCP_SND_BUF` doubled goodput (L1/L0 1.997–1.999; L2/L1 1.989–2.002) | M | `R/cell_summary.csv` (P1-*), runs `A/fa_P1*` | VERIFIED |
| C4 | Main-grid goodput is 96.8–100.4 % of `TCP_SND_BUF·8/RTT_ping` (RTT = median of ping probes 2–10, a post-data descriptive estimator; 1.06–1.12 per run with the registered average); implied cycle exceeds ping RTT by 1.2–1.9 ms at 50–200 ms (near resolution at 200 ms) | M | `R/results_tables.md` host-side table; `ping_pre.txt` per attempt | VERIFIED (host-side quantities only) |
| C5 | At 500 ms all six runs of a cell are identical because the metric counts whole buffers per window (resolution 0.88 %), not because variation is absent | M + S | per-second rows of e.g. `A/fa_P1L2500_r1_a1/host_iperf.csv` (exactly 65536 B/s); quantum column | VERIFIED |
| C6 | "Bytes exhausted, all sent" in 94.8–99.7 % of main-grid window samples; "bytes exhausted, unsent queued" in 0 of 205 198 window samples (observed zero at 20 ms) | M | `R/results_tables.md` state table; traces `A/*/instr.trace` | VERIFIED (as sampled) |
| C7 | All 1891 trace samples with unsent data lie before the window (latest 1.50 s after the first sample); none in or after it | M | all 114 traces; `R/summary.json` `unsent_nonzero_samples_before_window` / `_after_window`; `R/results_tables.md` | VERIFIED (as sampled) |
| C8 | `cwnd` never below `TCP_SND_BUF` and `snd_wnd` = 65535 in every main-grid window sample | M | `R/results_tables.md` sender-state table | VERIFIED (as sampled, 20 ms) |
| C9 | Sampled `snd_queuelen` max 12–31 pbufs of 44 (STOCK: 12 of 22); the queue limit was not observed at its cap | M | same table; `instr_dump.json` `snd_queuelen_max` | VERIFIED as sampled; "never refused" NOT claimed |
| C10 | In the main grid the binding sender-side limit is the send-buffer byte capacity, held by in-flight data awaiting ACKs (not under-occupied, not occupied-but-unsent) | I | C3, C4, C6, C8, C9; RFC 7323 §1 | SUPPORTED |
| C11 | The origin of the 1.2–1.9 ms per-cycle excess over ping RTT | I | C4; no aligned evidence | INCONCLUSIVE |
| C12 | "Byte space free" at 50 ms is non-monotonic in buffer size (L1 lowest), as in the 20-ms pilot | M | `R/cell_summary.csv`; `13_pilot_20ms.md` | VERIFIED (observation); cause INCONCLUSIVE |
| C13 | Precision objective (95 % half-width ≤ 2 pp) met for "byte space free" and "bytes exhausted, all sent" in all 19 cells (max 0.79 pp); not established for "unsent queued" | M | `R/cell_summary.csv` `*_hw95`, `*_precision_met` | VERIFIED |
| C14 | At 0 ms, goodput (29.7–32.0 Mbit/s) does not increase with buffer; byte space free ~95 %; QEMU 0.93–1.79 CPU-s/s; host-stall signature in all 18 runs (16 N8-flagged) | M | `R/cell_summary.csv` PC-*; `hostmon.csv` per attempt | VERIFIED |
| C15 | At 0 ms the send buffer is not the binding limit | I | C14 | SUPPORTED |
| C16 | What limits the sender at 0 ms (emulated CPU, host scheduling, stack cost) | I | C14 | INCONCLUSIVE |
| C17 | Pinning control: no difference observed between STOCK and PINNED at 50 and 500 ms (−0.34 % at 50 ms; one low PINNED run, which also has the lowest span ratio — descriptive, not a clock-rate claim) | M | `R/cell_summary.csv` PN-*; `A/fa_PNPIN050_r6_a1` | VERIFIED as observed; equivalence NOT claimed |
| C18 | The 4 VALID_ANOMALOUS flags at 500 ms are N8 trailing-bin artefacts (partial row after 60 s); the 16 at 0 ms coincide with host stalls | M | `R/run_table.csv` `n8_location`, `hostmon_ts_gaps`; `A/fa_P1L2500_r1_a1/host_iperf.csv` | VERIFIED (co-occurrence); stall cause INCONCLUSIVE (`11` N12) |
| C19 | `snd_buf > 0` ("byte space free") does not establish application limitation | M (exploratory) + S | `docs/tfg_alpha/queue_count_study/final_audit.md` §3 (N20/K3), n = 2 per cell, verdict INCONCLUSIVE | SUPPORTED (direct counterexample, exploratory) |
| C20 | Byte-space waits never return `ERR_MEM` on the blocking write path; only pbuf-queue exhaustion does | S (+ exploratory M) | `api_msg.c:1542-1553`, `tcp_out.c:316-336`; `08` K11 | VERIFIED (source) |
| C21 | `tcp_poll` cannot sample an active bulk transfer (poll timer reset per ACK); `tcp_sent` sampling is rate-correlated and phase-biased | S + M | `tcp_in.c:1203`; `01` F27–F28; `08` | VERIFIED |
| C22 | The sampler perturbs throughput undetectably at 100 ms (Phase 0) | M | `12` P0-C-2 (post-hoc exclusion of 2 runs flagged) | SUPPORTED at 100 ms; NOT measured at 20 ms |
| C23 | `TCP_SND_BUF = 65536` truncates to 0 in the u16 `snd_buf` | S | `01` F33 (`-Woverflow` text not archived, `11` N4) | VERIFIED (type chain) |
| C24 | 32768 is the largest value tested, not the largest feasible | — | design | narrowing statement |
| C25 | Host and guest windows are not aligned; no joint-clock quantity is computed | S + M | `alpha_protocol.md` §5; `11` N23; span ratios 0.960–1.000 | VERIFIED (as a limitation) |
| C26 | Practical sizing: goodput ≈ `TCP_SND_BUF/RTT` at 50–500 ms in this stack/testbed | I | C3, C4, C10 | SUPPORTED, scope-limited (documented property, not a new result) |

## Claims deliberately narrowed or withdrawn in Alpha

| Former wording | Alpha wording | Reason |
|---|---|---|
| "`mech_app_limited` = application-limited" | "byte space free" | C19 |
| "the queue did not bind anywhere" | "not observed at its cap in 20-ms samples" | sampling (C9) |
| "segment-pool usage recorded at every cell" | not recorded at all | `instr.c` has no pool counter (`08` note) |
| "every run carries proof that the clock did not drift or stall" | guest-tick self-consistency only | C25 |
| "32768 = largest reachable point" | largest tested | C24 |
| "ERR_MEM on snd_buf/snd_queuelen exhaustion" | ERR_MEM on queue exhaustion only | C20 |
| "SD = 0 at 500 ms" read as no variability | metric quantization | C5 |

## Final evidence review (2026-11-30)

One read-only review of the consequential claims and the changed measurement path (evidence-auditor): **PASS WITH QUALIFICATION**. No measurement-path defect that could misclassify an attempt; 114/114 mechanically valid under alpha-1; no joint-clock quantity computed. Eight MINOR wording/precision corrections were applied (C4 range and estimator disclosure, ping/metric resolution, C7 recount over all 114 traces, C17 span-ratio wording, per-run max of byte space free, "not indicated" for CPU saturation, qdisc direction, the instrument check phrased as consistency, span ratio 0.73 marked as from an INVALID exploratory attempt). No claim was reversed and no re-run was required.
