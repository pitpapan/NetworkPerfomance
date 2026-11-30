# Queue-count exploratory study: final evidence audit (2026-11-30)

**Scope.** This audit is read-only with respect to the evidence. It runs no new
attempt and changes no firmware, harness, gate, analysis code, threshold, validity
class or raw file. The original eight-attempt verdict stays **INCONCLUSIVE**, both
supplementary attempts stay **INVALID**, and protocol v1 + A01 + A02 and the
supplement's pre-registration are unchanged.

What this audit changes is wording, in `analysis.md`, `supplementary_4096/analysis.md`,
`docs/tfg_evidence/11_open_problems.md`, `05_invalid_superseded_claims.md` and one
sentence of `08_design_rationale.md`.
- Superseded text is kept, struck through, next to a bracketed correction tagged
  **[Audit K*n*]**.
- Corrections K1–K12 are listed in §4.

**This audit concludes the queue-count exploratory study.**

All numbers below are recomputed from the raw files in
`docs/tfg_evidence/raw_logs/queue_count_pilot/attempts/<run_id>/` (`instr.trace`,
`instr_dump.json`, `qdiag_dump.json`, `host_iperf.csv`, `meta.txt`, `hostmon.csv`).
They agree with `results.csv` and `processed/*.json`.

---

## 1. Send-buffer and queue terminology

### `snd_buf`

- **Meaning (SOURCE).** `snd_buf` is "Available buffer space for sending (in bytes)"
  (`components/net/lwip/lwip-2.0.3/src/include/lwip/tcp.h:271`). It counts **free**
  byte capacity, not occupancy.
- **How it is sampled.** `applications/instr.c:342` copies `target->snd_buf` under the
  core lock. The trace stores it as column 3 of `instr.trace`; the header line is
  printed at `instr.c:707`.
- **Metric.** `snd_buf_zero_frac` = (number of window samples with `snd_buf == 0`) /
  (number of window samples) (`scripts/analyse.py:165`). The window is the guest-tick
  window [t0 + 3 s, t0 + 60 s), where t0 is the first sample's tick
  (`analyse.py:154-157`).
- **Raw recount for the three valid 4096-B attempts:**

  | Run | `snd_buf == 0` / window samples |
  |---|---|
  | `qpilot_A1_1` | 2778 / 2849 = 0.9751 |
  | `qpilot_A2_1` | 2765 / 2847 = 0.9712 |
  | `qpilot_A2_2` | 2737 / 2846 = 0.9617 |

  In **every** one of these samples, `unsent == 0` and `inflight == 32768`.
- **Correct reading.** In 96.2–97.5 % of window samples the **available byte capacity
  was exhausted**: the 32768-B send buffer was fully occupied, entirely by
  sent-but-unacknowledged data. "Empty" is wrong; it appeared only in the
  coordinator's chat summary of 2026-11-30, not in any repository file. The
  repository wording "`snd_buf == 0` in 96–98 %" was correct but terse, and it is now
  spelled out (**K1**).
- **Buffer state is not the same as application state.**
  - `PEND_BYTES` = a write was pending with a byte-wait reason *and* live
    `snd_buf == 0`. It was 82–84 % of samples.
  - The remaining full-buffer samples (≈ 13–14 %) had no write pending in lwIP.
  - "Buffer full" therefore describes the sender's PCB, and "blocked on byte space"
    describes the application's write. Both are reported, separately.

### `snd_queuelen`

- **Meaning (SOURCE).** `snd_queuelen` is "Number of pbufs currently in the send
  buffer" (`tcp.h:273`). It is incremented by `pbuf_clen()` (`tcp_out.c:517`, `:616`),
  and `TCP_SND_QUEUELEN` is documented as "TCP sender buffer space (pbufs)"
  (`opt.h:1208`). It counts **pbufs, not segments** (**K2**).
- **The two counts differ at 4096 B (OBSERVED).**
  - Queued bytes per pbuf, median 1365.3, means 32768 B occupied 24 pbufs.
  - At MSS 1460 the same bytes are about 22.4 segments.
  - 1.66–1.75 pbufs were added per accepted write.
- **They coincide at 32 B, but only by observation, not in general.** Exactly 1 pbuf
  was added per accepted write (`tw_pbuf_hist` 100 % "1"), and the mean `tap0` frame
  was 86 B.

### Source-reading error in `08`

`08_design_rationale.md:135-137` states that the blocking write path's flow control is
"`tcp_write()` returning ERR_MEM on snd_buf / snd_queuelen exhaustion".

- **Correct for `snd_queuelen`. Wrong for `snd_buf` (K11).**
- **Source.** `lwip_netconn_do_writemore()` clips a blocking write to `tcp_sndbuf()`
  (`api_msg.c:1542-1553`). With no space it calls `tcp_write(len = 0)`, which returns
  `ERR_OK` (`tcp_out.c:316-317`). So the byte check at `tcp_out.c:321-325` is never
  reached with `len > snd_buf`.
- **Observed in all six 4096-B attempts:**
  - `tw_bytes@tcp_out.c:324` = 0 and `wm_errmem` = 0;
  - byte waits went through `wm_avail_zero` = `wm_zero_len_ok` = `tw_commit_zero_len`,
    2267–3417 times per attempt.
- **Observed in all four 32-B attempts:** every ERR_MEM was a queue-full refusal
  (`wm_errmem` = `tw_qfull@tcp_out.c:336` = 6356 / 6432 / 3977 / 3632).
- No design decision in `08` depends on this sentence.

---

## 2. Cross-clock comparability

### What each quantity is (code)

- **Guest elapsed** = `sample_span_ticks / tick_per_second` from `instr_dump.json`,
  i.e. first to last sampler tick, attach → detach (`gate_attempt.py:172-180`).
- **Host elapsed** = iperf's summary row `end − start`, i.e. the receiver's connection
  duration on the host clock (`analyse.py:149`).
- **Ratio** = guest elapsed / host elapsed (`analyse.py:429-430`). The numerator and
  denominator do not have the same endpoints (sampler attach/detach vs. iperf
  connection start/end). The ratio is therefore an approximate average rate. It is
  **not** a measurement of window alignment.
- **Goodput window** = the 57 one-second iperf rows with 3 ≤ t_start < 60, host clock,
  origin = iperf's per-connection t = 0. The origin event is internal to iperf and NOT
  VERIFIED from source.
- **Guest-state window** = [t0 + 300, t0 + 6000) ticks (100 ticks/s), where t0 is the
  first sample after `instr_attach_client_socket()` (`iperf.c:243-244`).

### The only cross-clock anchors

- **`iperf -c`** is timestamped on the host (`meta.txt` `client_cmd_unix`).
- **The stop poll** records host wall time (`stop_cmd_utc`), how far the host CSV had
  got (`host_end_s_at_stop`), and the guest report count (`guest_reports_at_stop`).
  The harness polls every 0.5 s (`run_attempt.sh:134-137`).
- **The guest's 12th 5-s report** marks ≥ 60 guest-s after `tick1` (`iperf.c:258-274`).
  The sampler's periodic soft timer is started at attach (`instr.c:564`), before
  `tick1` is read, and first fires one 2-tick period later. So t0 − `tick1` is
  normally ≤ 20 ms, and the guest window's end (t0 + 60 s) comes **no later than**
  about 20 ms after the 12th report. The 20 ms figure is not verified per attempt: a
  delayed soft-timer thread would make it larger.
- No console line carries a host timestamp, and no host record carries a guest tick.

### Bounds per attempt

The bound in the last column is **U − 60 s**, where U is `iperf -c` → stop command on
the host clock:
- the guest window had ended by U (plus the ≈ 20 ms above);
- the host window ends 60 s after host t = 0;
- host t = 0 falls after `iperf -c` and ≤ 0.6 s after it (first CSV row seen at
  +1.41 to +1.60 s).

| Run | Class | Guest elapsed (s) | Host elapsed (s) | Ratio | Goodput window (host) | Guest window (ticks) / samples | Stop condition met last | U (s) | Guest window ends ≤ … after host window end |
|---|---|---|---|---|---|---|---|---|---|
| `qpilot_A1_1` | VALID_NORMAL | 60.66 | 60.9 | 0.9961 | [3,60) s, 57 rows | 1340–7040 / 2849 | host | 61.05 | 1.05 s |
| `qpilot_A2_1` | VALID_NORMAL | 60.34 | 60.9 | 0.9908 | same | 1322–7022 / 2847 | host | 61.05 | 1.05 s |
| `qpilot_A3_1` | VALID_NORMAL | 60.57 | 61.3 | 0.9881 | same | 1313–7013 / 2848 | guest | 61.44 | 1.44 s |
| `qpilot_A4_1` | VALID_NORMAL | 60.26 | 60.6 | 0.9944 | same | 1319–7019 / 2848 | host | 60.75 | 0.75 s |
| `qpilot_A4_2` | VALID_NORMAL | 60.25 | 62.8 | 0.9594 | same | 1310–7010 / 2841 | guest | 62.98 | 2.98 s |
| `qpilot_A3_2` | VALID_NORMAL | 60.50 | 61.3 | 0.9869 | same | 1342–7042 / 2849 | guest | 61.42 | 1.42 s |
| `qpilot_A2_2` | VALID_NORMAL | 60.25 | 60.8 | 0.9910 | same | 1321–7021 / 2846 | host | 60.94 | 0.94 s |
| `qpilot_A1_2` | INVALID | 60.49 | 63.9 | 0.9466 | same | 1369–7069 / 2834 | guest | 64.00 | 4.00 s |
| `qpilot_sup_A1_1` | INVALID | 60.60 | 82.7 | 0.7328 | same | 1262–6962 / 2822 | guest | 82.80 | 22.80 s |
| `qpilot_sup_A2_1` | INVALID | 60.32 | 60.8 | 0.9921 | same | 1224–6924 / 2846 | host | 60.88 | 0.88 s |

### Conclusion: same real interval NOT ESTABLISHED, for every attempt

- **Start.** No common timestamp exists. Handshake reasoning puts both origins at the
  connection's establishment: the guest→host path is undelayed, so the guest's
  connect return and the host's accept coincide closely. That depends on iperf's
  unverified t = 0 event. **UNVERIFIED.**
- **End.** Only the upper bounds in the table exist.
  - **Lower bound:** none can be derived from the evidence. One would need the
    unverified assumption that the guest tick count never runs ahead of host time.
  - **Where the guest condition was met last,** the 12th report appeared within the
    final 0.5-s poll interval, so it landed near U. The guest window end precedes the
    12th report by an unmeasured reporting lag.
- **Inside the window.** Guest samples are spaced in guest ticks. Lost ticks compress
  real time unevenly, so guest-state fractions weight host seconds non-uniformly. The
  size of this effect is not measured.
- **No correction factor is applied.** The earlier ratio-based estimates ("guest
  window ends ~2.5 s / ~22 s after", i.e. 60/r) are withdrawn as unestablished
  (**K9**).

### The four valid 32-B attempts

- `qpilot_A3_1` and `qpilot_A3_2` end within ≤ 1.44 s and ≤ 1.42 s; the guest
  condition was met last in both.
- `qpilot_A4_1` ends within ≤ 0.75 s; the host condition was met last.
- `qpilot_A4_2` ends within ≤ 2.98 s, the guest condition was met last, and it has the
  lowest ratio of any valid attempt (0.959). Its window also contains a host
  disturbance: run-delay peaked at 522 ms/s about 15 s after `iperf -c`, idle fell to
  5 %, and there were 19 guest sampling gaps longer than 2 ticks.

### What does and does not depend on alignment

- **Independent of alignment:**
  - **G1 and every queue/refusal/class metric** (`snd_queuelen` at limit,
    `PEND_QFULL`, `tw_qfull` counts, pbufs per write) are guest-window-only.
  - **G2 and the ×1.879 / ×1.796 ratios** are host-window-only.
  - Each is internally consistent on its own clock.
- **Dependent on alignment (joint host-goodput + guest-state statements):**
  - "goodput ≈ 1408 B per ~107 ms";
  - "goodput ≈ `TCP_SND_BUF`/RTT";
  - "at Q = 88 goodput rose while no write was pending in 64–76 % of samples".
- These pair windows that may differ by up to the bound above at the end, plus an
  unverified start offset. They are reported as descriptive juxtapositions on
  unaligned windows, not as time-matched measurements.
- **The dual-clock stop rule (A02)** guarantees **sufficient collection on both
  clocks** (guest span ≥ 60.25 s in all ten attempts). It does **not** synchronise
  the two windows.
- **Goodput correctness is a separate question, and it holds.** Bytes in host [3,60)
  × 8 / 57 s, reproduced exactly in all ten attempts (see
  `supplementary_4096/analysis.md` §1).

---

## 3. Causal interpretation: what kind of evidence each claim rests on

| Claim | Evidence type | Status |
|---|---|---|
| A3 (32 B, Q = 44): writes refused because the pbuf queue was full while byte space was free | **Direct, instrumented.**<br>- Windowed refusals at `tcp_out.c:336`: 6001 / 6085.<br>- `PEND_QFULL` in 61.2 % / 66.4 % of samples; in every such sample the live `snd_queuelen` was at 44 and `snd_buf ≥ 32 B` (`s_qfull_live_full` = `s_pendq_space` = `s_pend_qfull`).<br>- 0 byte waits; 1 pbuf per write. | OBSERVED, n = 2 (exploratory) |
| A4 (Q = 88): queue limit still reached, less often | **Direct.**<br>- Windowed refusals 3749 / 3518.<br>- `PEND_QFULL` 24.4 % / 36.4 %; `snd_queuelen` at 88 in 31–43 %. | OBSERVED, n = 2 |
| Raising Q raised goodput ×1.879 / ×1.796 | **Association under a manipulated factor.** Two counterbalanced pairs, host clock. Q is confounded with the image build (`protocol.md` §5). | OBSERVED effect of the Q change (with its image); no statistics |
| The goodput gain *is* relief of the queue limit, in full | **Not established.**<br>- Queue blocking fell, which is direct.<br>- But at Q = 88 no write was pending in lwIP in 63.6–75.6 % of samples: a further, unidentified limit.<br>- The gain stayed below ×2 (cap/RTT would give ≈ 0.21 Mbps; observed 0.199 / 0.188).<br>- The shares of the effect are not decomposed. | Qualified: queue relief is the only *identified* pathway, not shown to be the whole magnitude (**K7**) |
| A3 goodput ≈ 44 × 32 B per RTT (1408 B per ~107 ms) | **Throughput-based inference.** Arithmetic between host goodput and guest-observed inflight, on unaligned windows. | Consistency only (**K4**) |
| 4096 B: Q not binding | **Direct.**<br>- `snd_queuelen` max 24–25 pbufs, 0 queue refusals, 0 ERR_MEM.<br>- `snd_buf == 0` in 96–98 %. | OBSERVED, 3 valid attempts |
| 4096 B: goodput ≈ `TCP_SND_BUF`/RTT | Throughput-based inference, unaligned windows | Consistency only (**K4**) |
| N20: formal rule mislabels queue blocking | **Direct counterexample.**<br>- All four valid 32-B windows are 100 % `mech_app_limited`, whose only criterion is `snd_buf > 0`, i.e. available byte capacity.<br>- Yet 24–66 % of the same samples are `PEND_QFULL`: a pending write refused at `:336`, with a full live queue.<br>- `snd_buf > 0` therefore does not establish application supply limitation.<br>- The `NO_PENDING` samples are not shown to be application-limited either. | OBSERVED (**K3**) |
| QEMU CPU 715–830 ms/s at Q = 88 means a CPU bottleneck | **Not supported.**<br>- The value is summed over all QEMU threads per wall second.<br>- It rose with packet rate (≈ 780 writes/s).<br>- It stayed below one core-second per second and below the 900 ms/s screen.<br>- Guest CPU is not instrumented. | UNVERIFIED hypothesis only (**K5**) |
| Platform stalls (`qpilot_A1_2`, `qpilot_sup_A1_1`) | **Direct for "QEMU was runnable but not running"** (`hostmon` run-delay). The *location* (inside the Ubuntu VM vs. below it) and the *cause* are not identified. `qpilot_sup_A1_1`'s signature (high run-delay with 56–88 % idle, steal 0) is compatible with a locus below the VM. It does not exclude in-VM scheduling causes that were not checked. | Location and cause UNIDENTIFIED (**K6**) |
| VS Code caused `qpilot_A1_2`'s stall | **Weakened.** The largest disturbance of the study (`qpilot_sup_A1_1`) occurred with no `~/.vscode-server` process before or after it. VS Code's contribution in the original session is not excluded. | Not supported (**K8**) |

### Invalid supplementary attempts

- **Eligibility.** They are ineligible for the registered comparison and for any effect
  or causal estimate: no R_sup, no goodput comparison, no "host state shifts goodput"
  finding (**K10**).
- **What they can still show:**
  - what the disturbance looked like;
  - that the guest-side state at both Q fell in the same qualitative category as the
    valid 4096-B attempts (`snd_buf == 0` most of the time, `snd_queuelen` ≤ 25 pbufs,
    0 refusals). That is a consistency observation, not a replication.
- **`qpilot_sup_A2_1`.** It failed only `gap_max_le_2x_interval`, and its host rows are
  complete. It is still INVALID, and "nearly valid" carries no weight.

---

## 4. Corrections made

| ID | Where | Old | New | Evidence |
|---|---|---|---|---|
| K1 | both `analysis.md` | "`snd_buf == 0` in 96–98 %" (terse); chat: "send buffer empty" | available byte capacity exhausted, buffer fully occupied by sent-but-unacked data | `tcp.h:271`; `analyse.py:165`; raw recount §1 |
| K2 | both `analysis.md` | "queue entry", "Queue max", "44 entries" | `snd_queuelen` = pbufs; pbufs ≠ segments at 4096 B | `tcp.h:273`, `tcp_out.c:517/616`, `opt.h:1208`; 1365 B per pbuf |
| K3 | both `analysis.md`, `11` N20 | "the formal rule labels the queue-blocked sender as application-limited" | precise counterexample statement | §3 row N20 |
| K4 | both `analysis.md` | per-RTT arithmetic listed among direct findings | labelled throughput-based inference on unaligned windows | §2, §3 |
| K5 | `supplementary_4096/analysis.md` (C; implications) | "the 32-B Q = 88 cell runs close to QEMU's CPU capacity"; "per-packet emulation cost is plausible" | not established; CPU figure is not evidence of a bottleneck | `hostmon` definition; values |
| K6 | both `analysis.md`, `11` N12 | "suggests a cause below the Linux VM"; "B1/R13 platform pattern" without a location caveat | location and cause unidentified; signature compatible with, not indicative of, a sub-VM locus | §3 |
| K7 | both `analysis.md` | "raising q to 88 raised small-write goodput … and reduced queue-full blocking" (read as full attribution) | observed effect; magnitude not attributed to queue relief alone | §3 |
| K8 | `analysis.md` | VS Code as a possible trigger | explicitly weakened by `qpilot_sup_A1_1` | `supplementary_4096/host_env/*.txt` |
| K9 | `supplementary_4096/analysis.md` §1.5(a) | "guest window ends up to about 2.5 s / about 22 s after the host window" (60/r) | alignment not established; bounds from the stop record only | §2 table |
| K10 | `supplementary_4096/analysis.md` (C) | "Host state changes absolute large-write goodput by a few percent between sessions" | not established; rests on an INVALID attempt | §3 |
| K11 | `08_design_rationale.md:135-137` | "ERR_MEM on snd_buf / snd_queuelen exhaustion" | ERR_MEM only on queue exhaustion; byte waits use the zero-length write path | §1 |
| K12 | `analysis.md` execution table | `qpilot_A2_1` guest span 60.25 s | 60.34 s (transcription error; `results.csv` and the ratio 0.991 always used 60.34) | `instr_dump.json` `sample_span_ticks` = 6034 |

`05_invalid_superseded_claims.md` rows 15–19 record K5, K9, K10, K11 and the chat-only
"empty" wording (K1).

---

## 5. Final research assessment

### Directly verified findings (valid attempts; instrumented sender state)

1. **32 B, Q = 44.** lwIP refused writes on the **pbuf queue-count** limit while
   ≥ 96 % of the byte buffer was free, and never on byte space. Both valid attempts
   show it.
2. **32 B, Q = 88.** The queue limit was still reached, but blocking on it fell from
   61–66 % to 24–36 % of samples.
3. **Goodput response to Q.** Raising Q from 44 to 88 multiplied small-write goodput
   by ×1.879 and ×1.796 in two counterbalanced pairs. In the single valid large-write
   pair, it changed goodput by ×0.997.
4. **4096 B.** Available byte capacity was exhausted in 96–98 % of samples. The pbuf
   queue never exceeded 25 of 44/88, and there were no queue refusals and no ERR_MEM.
   Byte waits used the zero-length write path.
5. **N20 observed.** The formal three-way rule classified the queue-blocked 32-B
   sender 100 % `app_limited`.
6. **Platform.** Stalls on this host invalidated 3 of 10 real attempts. One occurred
   with VS Code absent.

### Supported but qualified mechanism interpretations

- For sub-MSS `TCP_NODELAY` writes, the pbuf queue count binds before the byte buffer,
  and raising Q raises that cap.
  - **Support:** SOURCE plus direct observation.
  - **Qualifiers:** exploratory, n = 2 per cell, one image per cell, a documented lwIP
    property.
- The Q gain is consistent with queue relief as its main *identified* pathway, but the
  magnitude is not decomposed.
- At 4096 B the queue is not binding because the byte limit is reached at ≈ 24 pbufs.
  This explains the near-zero response in the one valid pair. It is not demonstrated
  to the registered standard (G3).

### Unverified hypotheses

- What limits the 32-B sender at Q = 88 when it is not blocked in lwIP.
- Any CPU bottleneck.
- The location and cause of the platform stalls.
- A VS Code contribution.
- iperf's t = 0 event.
- Cross-clock alignment of the windows.

### Measurement and external-validity limitations

- **Sample and design:**
  - n = 2 per cell (1 valid large-write pair) and screening thresholds, not
    statistics;
  - compile-time Q confounded with build layout;
  - diagnostic overhead not measured as a separate arm;
  - the receiver's ACK behaviour not captured.
- **Clocks:** two clocks, alignment not established, and no clock-rate gate
  (`qpilot_A4_2`, ratio 0.959, is VALID_NORMAL).
- **Platform and range:**
  - a 2-vCPU VirtualBox VM with recurring stalls;
  - QEMU emulation, not hardware;
  - one RTT (100 ms one-way netem), one `TCP_SND_BUF` (32768), two write sizes,
    lwIP 2.0.3.
- **Status:** exploratory, outside Phase 1.

### Actual academic contribution

- **A sender-side diagnostic.** It separates byte-capacity waits, pbuf-queue refusals
  and no-pending states on lwIP's blocking write path.
  - Its gate-off identity with formal images is proven.
  - It carries a synthetic self-test and internal consistency checks (classes
    exhaustive; every `PEND_QFULL` sample had a full live queue).
- **A known-mechanism case observed in the sender's own state.** It exposes a blind
  spot of the formal attribution rule: `snd_buf > 0` ≠ application-limited (N20).
- **Direct pbuf-count evidence consistent with the frozen design's premise** that
  `TCP_SND_QUEUELEN` = 44 does not bind at 4096-B writes.
- **Methodological findings:**
  - guest/host clock divergence, and the need for the dual-clock stop;
  - window alignment as an open limitation;
  - stall prevalence on this platform;
  - a corrected source-level account of the byte-wait path (K11).
- **Not a contribution:**
  - a new TCP mechanism;
  - a statistically supported effect size;
  - a validated large- vs small-write contrast.

### Is the queue-limited case usable as a validation example for the attribution method?

**Yes, with qualifications, and in a specific sense.**
- **Why it qualifies.**
  - The A3 case has an independently known ground truth: a documented lwIP property,
    with the prediction P2 registered from source before data.
  - G1 held in both valid attempts.
  - G1 rests only on guest-side sender state, so it is unaffected by the cross-clock
    issue.
- **What it validates:**
  - that joint sender-state evidence (`snd_buf`, `snd_queuelen`, write-path refusal
    reason) can identify a queue-count limitation with byte capacity available;
  - and, as a **negative** example, that the formal three-way `mech_*` rule cannot
    identify it (N20).
- **What it cannot be presented as:** a validation of the formal rule.
- **The INCONCLUSIVE verdict** concerns the full screen, specifically the large-write
  control G3. It does not negate the G1 observation, but it means the study as a whole
  did not reach GO.
- **Remaining limits on the case:** it is exploratory (n = 2, gated diagnostic image,
  one image per cell). Under `protocol.md` ("Status"), using it in the thesis needs a
  separate, explicitly recorded decision; this audit does not take it.
