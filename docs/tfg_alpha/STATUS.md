> **Superseded (2026-11-30):** this is the historical Alpha version. The current draft and its register, status and reproduction notes are in `docs/tfg_beta/` (`STATUS.md` first); corrections are listed in `docs/tfg_beta/claims.md` and `docs/tfg_evidence/05_invalid_superseded_claims.md` rows 20–31.

# Alpha status — 2026-11-30

**Branch:** `thesis/alpha` (from `clean-benchmark` `23e7c1f`), pushed to `origin`.
**Protocol:** `alpha-1` (`bsp/qemu-vexpress-a9/experiment/alpha_protocol.md`).

## Commits

| Commit | Content |
|---|---|
| `d82078e` | baseline; queue-count records imported from `2733eeb` with provenance; tracked `iperf.c` reconstruction |
| `e8dc15e` | protocol amendment `alpha-1` (before any formal observation); current-state docs reconciled |
| `bcfd4ec` | formal runner, collector amendment, images, 25-check test suite, readiness runs |
| `88079bc` | campaign-driver fix (orchestration only; a launch halted before any attempt) |
| `baf8379`, `68a98e3`, `ddae6c9` | formal data, rounds 1, 2–3, 4–6 |
| `41181c6`, `ac634d4` | thesis chapters 1–2 and 3–4 (written between measurement rounds) |
| `af05689` | formal analysis and generated results |
| `52dcebc` | chapters 5–8, claims register, status, reproduction; summaries reconciled |
| next commit | final evidence review (PASS WITH QUALIFICATION) and its eight wording/precision corrections |

## Measurement coverage

| Set | Cells | Planned | Attempts | VALID_NORMAL | VALID_ANOMALOUS | INVALID | Missing |
|---|---|---|---|---|---|---|---|
| main | 12 | 72 | 72 | 68 | 4 | 0 | 0 |
| platform | 3 | 18 | 18 | 2 | 16 | 0 | 0 |
| pinning control | 4 | 24 | 24 | 24 | 0 | 0 | 0 |
| **total** | **19** | **114** | **114** | **94** | **20** | **0** | **0** |

No replacement slot was used; none was exhausted; no pre-measurement abort.
Readiness (outside the formal set): `ready_L2_000_1` VALID_ANOMALOUS,
`ready_L2_500_1` VALID_NORMAL (`experiment/readiness_results.csv`).

Recorded deviation: one `git add` issued outside the harness during
`fa_P1L2050_r2_a1` (no disturbance observed; not reclassified).

## Where things are

| What | Path |
|---|---|
| Thesis draft | `docs/tfg_alpha/thesis_alpha.md` |
| Claims register | `docs/tfg_alpha/claims.md` |
| Reproduction | `docs/tfg_alpha/REPRODUCE.md` |
| Generated tables / figures | `docs/tfg_alpha/results/results_tables.md`, `results/figures/*.svg` |
| Per-run / per-cell data | `docs/tfg_alpha/results/run_table.csv`, `cell_summary.csv` |
| Ledger / collector rows | `bsp/qemu-vexpress-a9/experiment/formal_attempts.csv`, `results.csv` |
| Raw evidence | `docs/tfg_evidence/raw_logs/formal_alpha/attempts/<run_id>/` |
| Closed queue-count study | `docs/tfg_alpha/queue_count_study/` (copies; raw at `2733eeb`) |

## Status of the Alpha deliverable

**ALPHA_COMPLETE** in the sense of the handoff (final read-only evidence review: PASS WITH QUALIFICATION, corrections applied): every registered cell has its
six accepted repetitions, the registered analysis is produced, and every chapter
has substantive text. This is a draft for review, not a defended or
supervisor-approved thesis.

## Remaining blockers for a defensible final submission

1. **Supervisor-approved title and institutional template**: none in the
   repository; the draft uses a working title and plain Markdown.
2. **Queue-count raw evidence**: available only at `2733eeb` on the local branch
   `experiment/queue-count-pilot`, which is not pushed. If that branch is lost, the
   copied reports are the only record (decision for the user: push it or archive it).
3. **Sampler cost at 20 ms** is not measured (Phase 0 measured 100 ms only); the
   thesis states this as a limitation.
4. **Figures** are hand-written SVG checked geometrically, not visually rendered
   on this host (no rasterizer installed); they should be viewed once.
5. **`-Woverflow` text for 65536** (`11` N4) is still not archived verbatim.
6. A final language and format edit for the institution, and a check of the
   cited bibliographic details against the institution's style.
