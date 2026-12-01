# Beta status — 2026-11-30

**Branch:** `thesis/alpha` (Beta revision on top of `e7b048d`), pushed to `origin`.
**Data:** the 114 formal attempts of protocol `alpha-1`, unchanged (no new measurement).
**Draft:** `docs/tfg_beta/thesis_beta.md`, review copy `docs/tfg_beta/thesis_beta.pdf`.
**Title:** provisional ("Instrumented Analysis of TCP Sender-Side Resource Limits in
RT-Thread/lwIP under Controlled Network Delay"); not supervisor-approved.

## Scope of the revision

A bounded Alpha-to-Beta revision addressing seven findings of an independent review. No
new experiment, no change to any recorded classification, raw file, or the registered
`alpha-1` protocol (cells, windows, gates, replacement and analysis contract). New harness
behaviour applies only prospectively (`alpha-1.1`, `alpha_protocol.md` §9).

| # | Finding | What changed | Where |
|---|---|---|---|
| 1 | Host CPU telemetry | Per-interval amounts separated from rates normalized by elapsed wall time; "missed samples" re-read as late monitor intervals (nothing lost, resolution lost); telemetry restricted to the transfer period; QEMU at 0 ms is 0.93–0.96 CPU-s/s with no trend (Alpha: 0.93–1.79 and a trend, both artefacts); co-occurrence of dips with late intervals shown non-discriminating (182/184 unflagged bins overlap); "dips coincide with host stalls" withdrawn; N8 bins rebuilt with the collector's own code and dip depths taken from interior bins only (55.6–79.9 %, not 46–78 %) | `analyse_formal.py` `hostmon()`, `n8_bins_vs_late()`; thesis §3.7, §5.1, §5.4, §6.5; C14, C18, C31–C33 |
| 2 | Unsent-state precision | Zero-variance category reported `not_assessable` (the generated CSV previously said `yes`); text no longer implies zero uncertainty; no bound is attached to the observed zero | `analyse_formal.py`; thesis §5.3, §6.4; C13 |
| 3 | Sampler overhead | Phase 0 OFF vs FULL-20 ms at L0/50 ms incorporated and recomputed from raw (+0.77 % mean, paired −0.58…+3.78 %); "cost not measured at 20 ms" corrected; FULL-below-FLOOR argument withdrawn; limits stated | `phase0_sampler_cost.py`, `results/phase0_sampler_cost.md`; thesis §3.6; C22; `12` and `05` corrections |
| 4 | Source-level explanations | `ERR_MEM` conditions completed; `TCP_SNDLOWAT` "never consulted" corrected to "consulted only for select/poll events"; ACK/sent-callback path and blocking-write continuation in `tcpip_thread` described from source; `tcp_sent` rejection reworded; queue vs byte capacity separated | thesis §2.2, §3.3, §4.2; C20, C21, C27–C30; `08` corrections |
| 5 | Interpretation refinements | Ping reference (direction, idle path, resolution); implied cycle as an assumption visible only at 500 ms; 500-ms quantization bounds (cycle 495.7–504.4 ms); 0-ms results without causal attribution; clock endpoints; sampling-phase sensitivity raised as an untested hypothesis | thesis §5.2, §6.3–§6.5, §7; C4, C5, C25, C34, C36 |
| 6 | Queue-count evidence | `experiment/queue-count-pilot` pushed unchanged (`origin` = `2733eeb`); verdict `INCONCLUSIVE` and the two `INVALID` classifications preserved | remote branch; thesis §5.6; `REPRODUCE.md` |
| 7 | Reproduction, connection gap, figures | Replay vs new dataset separated; archived dataset closed (`FX_DATASET`); `alpha-1.1` guest/host connection cross-check (fixture-tested, not live); figures rendered and inspected, which exposed black rendering outside browsers (CSS variables), overlapping labels and a mislabelled tick axis — all fixed | `formal_lib.sh`, `run_formal.sh`, `alpha_gates.py`, `run_formal_campaign.py`, `record_formal.sh`, `build_formal_images.sh`, `collect_run_meta.sh`; `tests/test_alpha.sh` (34 checks); `REPRODUCE.md`; figures |

The thesis narrative was revised around the provisional title (abstract added; introduction,
objectives, related work, discussion, conclusions and the claims register made consistent).

## Verification performed

- `analyse_formal.py` regenerated all results: the previously published goodput and state
  numbers are unchanged; only the intended telemetry, precision and quantization columns
  changed or were added (checked column by column against `e7b048d`).
- All 114 archived attempts re-classified with the amended collector into a scratch file:
  every recorded column identical; `git status` shows no raw or ledger file modified.
- `tests/test_alpha.sh`: 34/34 pass (25 original + 9 new, including a fail-closed check for an attempt without a protocol version). `run_formal_campaign.py
  selftest`, `alpha_gates.py selftest`, `host_window.py selftest`,
  `parse_formal_console.py selftest` pass (all inside the suite).
- `netstat`/`list_tcps` and its output format are compiled into all four registered images
  (symbols and format strings checked in the ELF files).
- Figures rendered with cairosvg and inspected; PDF rendered and sample pages inspected.
- Bounded final review: see below.

## Coverage (unchanged)

| Set | Cells | Planned | Attempts | VALID_NORMAL | VALID_ANOMALOUS | INVALID | Missing |
|---|---|---|---|---|---|---|---|
| main | 12 | 72 | 72 | 68 | 4 | 0 | 0 |
| platform | 3 | 18 | 18 | 2 | 16 | 0 | 0 |
| pinning control | 4 | 24 | 24 | 24 | 0 | 0 | 0 |
| **total** | **19** | **114** | **114** | **94** | **20** | **0** | **0** |

## Bounded final review

One read-only review by the project's evidence-auditor (2026-11-30/12-01), limited to the
Beta changes. Verdict: **PASS WITH QUALIFICATION**. No defect could misclassify an attempt;
the alpha-1.1 gate fails closed; the cited numbers and lwIP line references were confirmed
except as below. All findings were corrected without new measurement:

| # | Severity | Finding | Correction |
|---|---|---|---|
| 1 | MAJOR | `REPRODUCE.md` exported `FX_DATASET` before running the tests; the tests assume the closed archive and could have launched live attempts in the new dataset | `test_alpha.sh` pins `FX_DATASET=formal_alpha`; `REPRODUCE.md` runs the tests with it unset |
| 2 | MAJOR | "most refills happen inside `tcpip_thread`" was not established by source; used to narrow a candidate | §2.2/§6.3 now say both threads refill (each new write starts in the application thread); no narrowing; C11 unchanged (INCONCLUSIVE) |
| 3 | MAJOR | 0-ms dip depths "46–78 %" included last-bin (trailing) flags | interior-bin depths 55.6–79.9 % (29 bins); 8 last-bin flags at 0 ms reported as the artefact; §7.5 extended |
| 4 | MINOR | analysis rebuilt N8 bins with a different count than the collector (35 vs 37 flagged) | bins rebuilt with `interval_gate.py` itself, asserted equal to the recorded flags; 25/37 |
| 5 | MINOR | normalized telemetry included idle seconds before/after the transfer | restricted to the transfer period: QEMU 0.93–0.96 CPU-s/s at 0 ms, `/proc/stat` 52–59 % |
| 6 | MINOR | §6.1 mixed main-grid and pinning telemetry | main-grid values (55–455 ms/s; run-delay ≤ 163 ms) |
| 7 | MINOR | "3–5 % at 50 ms" | 1.4–5.2 % |
| 8 | MINOR | median of nine 1-ms readings is a whole millisecond, not a multiple of 0.5 ms | corrected |
| 9 | MINOR | "every small write adds at least one pbuf" not universal (oversize tail) | qualified (`TCP_NODELAY`, no "more" flag) |
| 10 | MINOR | `tcp_out.c:316–317` cited for the whole zero-length write | `tcp_out.c:316–317, 404–407` |
| 11 | MINOR | `REPRODUCE.md`: re-classification differs in notes and depends on the host's default qdisc; script name | wording fixed; `build_pdf.py` |
| 12 | MINOR | protocol label hard-coded in the analysis | derived from the collector rows |

## Decisions requiring supervisor approval

1. **Title.** The provisional title is not approved; the registered research question and
   the narrower working scope (`alpha_protocol.md` §1) should be confirmed as the thesis's
   stated question.
2. **Post-data descriptive analyses.** The ping-median RTT estimator, the quantization
   bounds, normalized telemetry and the bin-overlap analysis were chosen after seeing the
   data. They are labelled as descriptive; the supervisor should confirm that this is an
   acceptable way to report them, or that they move to an appendix.
3. **Whether the evidence base is sufficient as is.** Open items that could only be closed
   by new measurement, which this revision deliberately did not do: sampling cost at L1/L2
   and 0 ms; sensitivity of state fractions to the sampling phase; a live run of the
   `alpha-1.1` connection cross-check. Each is stated as a limitation; the supervisor
   decides whether any is required before submission.
4. **Status of the exploratory queue-count study** in the final document (currently a
   separately labelled counterexample in §5.6, not formal evidence).
5. **Institutional template, language and citation style.** None exists in the repository;
   the draft uses plain Markdown/A4 PDF and a simple reference list.

## Remaining limitations (not blockers for review)

- Host telemetry is the VM's own accounting; the 0-ms dips and earlier host-side collapses
  have no identified cause (`11` N12, N22).
- Guest and host clocks are not aligned; no joint-clock quantity is computed (`11` N23).
- The `-Woverflow` text for 65536 is still not archived verbatim (`11` N4).
- The `alpha-1.1` cross-check has never run on a live attempt.

## Where things are

| What | Path |
|---|---|
| Beta thesis (Markdown / PDF) | `docs/tfg_beta/thesis_beta.md`, `docs/tfg_beta/thesis_beta.pdf` |
| PDF build script | `docs/tfg_beta/build_pdf.py` |
| Claims register | `docs/tfg_beta/claims.md` |
| Reproduction | `docs/tfg_beta/REPRODUCE.md` |
| Generated tables / figures | `docs/tfg_alpha/results/results_tables.md`, `results/figures/*.svg` |
| Phase 0 sampler-cost table | `docs/tfg_alpha/results/phase0_sampler_cost.md` |
| Per-run / per-cell data | `docs/tfg_alpha/results/run_table.csv`, `cell_summary.csv` |
| Ledger / collector rows | `bsp/qemu-vexpress-a9/experiment/formal_attempts.csv`, `results.csv` |
| Raw evidence | `docs/tfg_evidence/raw_logs/formal_alpha/attempts/<run_id>/` |
| Queue-count raw evidence | `origin/experiment/queue-count-pilot` (`2733eeb`); copies in `docs/tfg_alpha/queue_count_study/` |
| Alpha draft (historical) | `docs/tfg_alpha/thesis_alpha.md`, `claims.md`, `STATUS.md` |
