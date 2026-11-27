# Protocol amendment 01 — "fewer queue refusals at q = 88" is no longer a GO condition

| Item | Value |
|---|---|
| Amends | `protocol.md` **v1**, committed in `63d5d17` (sha256 of that file: `86450b9965c2fa56d2eae5477fb62d4284929fd1ccffdf8917cd7c91f64ae4e5`). The v1 text is preserved unchanged below a pointer to this file; `git show 63d5d17:bsp/qemu-vexpress-a9/experiment/exploratory/queue-count/protocol.md` reproduces it. |
| Resulting version | **v1 + A01** (recorded as `protocol_version` in `processed/summary.json`) |
| Date | 2026-11-27 |
| Requested by | the user, explicitly, before any measurement |
| Committed | in the commit that adds this file — before any pilot attempt directory exists |

## Evidence state when the amendment was made

**No pilot measurement had been collected.** At the time of this amendment:
- `docs/tfg_evidence/raw_logs/queue_count_pilot/attempts/` does not exist; no
  `run_attempt.sh` has ever run;
- `results.csv` lists all 9 scheduled attempts (1 smoke + 8) as `NOT_RUN`;
  `analysis.md` verdict `NOT_EVALUATED`;
- `scripts/preflight.sh` still fails on `tap0` (open problem B5);
- the only runtime artefacts are the boot checks (`raw_logs/queue_count_pilot/boot_checks/`),
  which used QEMU user-mode networking, carried no pilot traffic and contain no
  throughput or refusal number.

The amendment therefore cannot have been informed by pilot outcome data.

## The change

v1 `protocol.md` §10, criterion **G2**, read:

> **G2** (A4 fewer failures and faster), both pairs: windowed queue refusals A4 < A3,
> and windowed throughput A4/A3 ≥ 1.20.

From v1 + A01 it reads:

> **G2** (A4 faster), both pairs: windowed goodput (host-received throughput,
> `tput_window_mbps`) A4/A3 ≥ 1.20.

Queue-refusal counts stay in the analysis as **descriptive evidence only**: windowed
current-queue and projected-queue refusal counts and rates per second, refusals per
accepted write, and whether A4 shows fewer refusals than A3 per pair. None of these
gates the verdict.

## Rationale

1. **A larger queue can improve goodput while still being the binding constraint.**
   With 32-B writes, 88 entries hold about 2.8 KB, still far below `TCP_SND_BUF`. If
   one write is about one pbuf, raising q from 44 to 88 raises the queue cap but does
   not remove it. Goodput can then increase repeatably while the sender stays
   queue-limited. A requirement that refusals fall would reject exactly the outcome the
   q change is most likely to produce, if the mechanism is the one under test. The v1
   protocol had already registered this possibility as caveat P3′.
2. **Refusal counts depend on retry behaviour, not only on how tightly the queue binds.**
   A blocked blocking write is retried by `lwip_netconn_do_writemore()` from every
   `sent_tcp()` callback (one per ACK that acknowledges data, `api/api_msg.c:357`) and
   from `poll_tcp()` (`:315`). Each retry that finds the queue full is one refusal. The
   refusal count therefore scales with the ACK/callback rate and the write rate; a
   faster flow can produce *more* refusals per second at the same degree of
   limitation. "Fewer refusals" is neither necessary nor sufficient evidence that the
   q change relieved a queue limitation.
3. The question is still carried by the remaining conditions: direct queue-limit
   evidence with byte space available (G1), a repeatable goodput response in both
   small-write pairs (G2), the large-write control (G3), the competing-cause screen
   (G4), and the validity checks.

## What does not change

Everything else in v1: G1, G3, G4; STOP conditions S1–S4; every threshold in
`scripts/analyse.py` `TH`, including the G2/S2 comparison **A4/A3 ≥ 1.20**. The plan
wrote ">20 %"; v1 registered "≥ 1.20"; they differ only at exact equality, and the
registered form is kept. Also unchanged: the matrix (A1–A4), configurations and image
hashes, `schedule.csv` order and run_ids, two attempts per cell plus one smoke run,
attempt accounting and smoke rules (§8), all validity checks (§8), windowing and
metrics (§9), predictions P1, P2, P3, P3′ and P4 as predictions (§11), and the
limitations (§12).

## Superseded v1 statements

- §10 G2: the clause "windowed queue refusals A4 < A3, and".
- §11 P3′, last sentence: "G2 would fail and the rule would give INCONCLUSIVE, not GO."
  The prediction itself (q = 88 may still bind; refusals need not fall) stands, and is
  now checked descriptively.
- P3's "fewer queue refusals" part remains a registered directional *prediction*,
  reported as confirmed or not; it is no longer a condition.

## Interpretation note (added with the amendment, before data)

Under v1 + A01 a GO can coexist with continuing queue limitation at q = 88. In that
case `analysis.md` must say that the cap was **raised, not removed** (from G1-style
evidence computed for A4: queue-pending fraction, queue at the limit, refusals). It
must not say that q = 88 "removed" the limitation unless A4 itself no longer shows
queue-limit evidence. As in v1, GO only justifies *proposing* a separate validation
study.

## Code and test changes made with this amendment

- `scripts/analyse.py`: G2 is renamed `G2_A4_goodput_ratio_ge_threshold_both_pairs`
  and requires only the goodput ratio. Refusal counts, rates and per-write values are
  kept in its `detail` as descriptive fields. Queue-limit evidence for A4 is added as
  descriptive output. `processed/summary.json` records `protocol_version`.
- `scripts/test_pipeline.py`: new regression cases that satisfy every other GO
  condition while A4's windowed refusals are **unchanged** or **higher** than A3's.
  Both must give GO, never INCONCLUSIVE. A separate case checks that INCONCLUSIVE is
  still reached for an unrelated reason (failed large-write control G3).
