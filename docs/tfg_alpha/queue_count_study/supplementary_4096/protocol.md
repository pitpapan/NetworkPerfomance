# Supplementary 4096-B comparison (Q = 44 vs Q = 88), pre-registration

**Status: SUPPLEMENTARY to the exploratory queue-count pilot.** It is not part of
the pilot's registered design (`../protocol.md` v1 + A01 + A02) and not Phase 1
evidence. It runs **two** attempts and nothing else. Committed **before** either
attempt exists.

| Item | Value |
|---|---|
| Requested by | the user, 2026-11-29: "exactly two supplementary runs using a 4096 B application write size: Q=44 one run, Q=88 one run", same host environment, VS Code services shut down beforehand |
| Base commit | `06a2592` (pilot measurements, verdict INCONCLUSIVE) |
| Raw evidence | `docs/tfg_evidence/raw_logs/queue_count_pilot/attempts/<run_id>/` (written by the unchanged `run_attempt.sh`) and `.../queue_count_pilot/supplementary_4096/host_env/` |
| Derived outputs | `results.csv`, `processed/`, `analysis.md` in this directory |

## 1. Relation to the original pilot (fixed before data)

- The original 8-attempt verdict is **INCONCLUSIVE** and stays INCONCLUSIVE whatever
  these two attempts show. They are **not** a replacement for `qpilot_A1_2`, they do
  not form "pair 2" of the registered rule, and they do not enter
  `../results.csv` or `../processed/summary.json`.
- They are analysed only with each other. A supplementary Q = 44 result is never
  paired with an original Q = 88 result, or the reverse.
- The original pilot's analysis is not rerun or changed.

## 2. Configuration (unchanged except Q)

The two attempts use the pilot's existing images **A1** and **A2** unchanged. Their
sha256 values are verified against the build records by `run_attempt.sh` and
`preflight.sh`:

| Order | run_id | Image | Write (B) | `TCP_SND_QUEUELEN` | sha256 |
|---|---|---|---|---|---|
| 1 | `qpilot_sup_A1_1` | A1 | 4096 | **44** | `3b65d369052dc8e56d0d0201dc7df55a6ed07ee7a1f0f57843ff24591915dca3` |
| 2 | `qpilot_sup_A2_1` | A2 | 4096 | **88** | `f68026a3708aef3923e8aa65310f27c2df007b81b28d49d01c3d3c7429e47298` |

The only differences between the two attempts are `TCP_SND_QUEUELEN` and the image
build it implies, which `../protocol.md` §5 already registers as confounded with
build layout. Everything else is identical to the original A1/A2 cells
(`../protocol.md` §4): `TCP_SND_BUF` 32768, `MEMP_NUM_TCP_SEG` 96, `TCP_WND` 2048,
MSS 1460, netem `delay 100ms` on `tap0` (wrapper only), `TCP_NODELAY`, blocking
`send()`, 20 ms FULL-tier sampler, 60 s on both clocks (A02 dual-clock stop), 3 s
discard, and one fresh QEMU boot per attempt. The harness is unchanged
(`scripts/run_attempt.sh`, `qp_lib.sh`, `gate_attempt.py`, `analyse.py`).

## 3. Execution order (fixed now)

**Q = 44 (`qpilot_sup_A1_1`) first, then Q = 88 (`qpilot_sup_A2_1`)**, back to back.

Reason: this matches the order of the original pair 1 (`qpilot_A1_1` → `qpilot_A2_1`).
With one attempt per arm, order cannot be counterbalanced. Any slow drift between the
two attempts is confounded with Q, and this is reported as a limitation.

## 4. Procedure

1. **Before attempt 1:** VS Code is shut down: the Remote-SSH connection is closed and
   no `~/.vscode-server` process is left (stopped by the user, or by the coordinator
   with the user's explicit confirmation). The coordinator session runs from a
   terminal that does not belong to VS Code.
2. `supplementary_4096/host_env_snapshot.sh qpilot_sup_A1_1 pre`, which must exit 0.
3. `scripts/run_attempt.sh qpilot_sup_A1_1 A1`. This is the unchanged pilot procedure
   (`../protocol.md` §7 + A02): preflight, netem verified before and after, boot,
   ping, self-test, sampler setup, `iperf -c`, dual-clock stop, dumps, traces, quit.
4. `supplementary_4096/host_env_snapshot.sh qpilot_sup_A1_1 post`.
5. Steps 2–4 for `qpilot_sup_A2_1` with image A2, started straight after step 4.
6. Nothing else runs on the host from step 2 to the last snapshot: no builds, no
   analysis, no netem change, no git operation, no editor. Gating and analysis come
   afterwards.
7. Stop. No further attempt of any kind.

## 5. Validity criteria (existing methodology, unchanged)

Each attempt is classified by the unchanged `scripts/gate_attempt.py`, exactly as the
original attempts were (`../protocol.md` §8):

- **Formal criteria:** run_id match; `sample_count > 0`; bounds; `stale_count == 0`;
  timing drift ≤ 0.5 %; `gap_max ≤ 2×` interval; complete trace and a non-empty
  `[3,60)` window; N8 (`discard 3, bin 5, band 0.80, allow 0`: a collapse pattern or
  zero median gives `VALID_ANOMALOUS`, any other insufficiency gives `INVALID`); netem
  `delay 100ms` before and after; no qdisc drops or overlimits; no abnormal
  termination; boot banner matches the cell.
- **Pilot additions:** guest sample span ≥ 59.0 s; host connection ≥ 59.0 s and
  exactly one connection; `duration_reached=1`; self-test PASS on that boot; image
  sha256 matches the build record; `TCP_NODELAY` ret 0 and set on every sample; actual
  write size 4096 at the netconn layer; diagnostic and formal sample counts equal, ring
  aligned, traces join; detach stops the sampler.

`VALID_NORMAL` and `VALID_ANOMALOUS` count as valid (as in the original
`analyse.py`). A `VALID_ANOMALOUS` attempt is reported with its anomaly.

**Attempt accounting** (`../protocol.md` §8, unchanged):
- A failure **before** `iperf -c` is `ABORTED_PREMEASUREMENT`. That slot may be re-run
  once as `<run_id>b`. If the `b` attempt also aborts before measurement, the sequence
  stops and the blocker is reported; the next slot is not started on its own.
- A failure **after** `iperf -c` consumes the slot. It stays as `INVALID` and is not
  replaced. The second attempt still runs in its fixed position.
- No run_id is reused. Every attempt, valid or not, is kept with its reason.

## 6. Host-condition comparability (defined now)

The pair is **comparison-evaluable** only if all of the following hold:

- **V:** both attempts are valid under §5.
- **C1 (VS Code absent):** all four snapshots (pre and post, both attempts) report
  `vscode_server_process_count=0`.
- **C2 (same environment):** both attempts run on the same host boot (`boot_id`), the
  same harness commit with a clean tree (`harness_git_head`, `harness_git_dirty=0`),
  the same netem (verified by the harness), and the same coordinator session, back to
  back. No package or build activity appears in any snapshot.

**C3 (descriptive, no threshold):** the per-second `hostmon` values over each
attempt's measurement window are reported side by side: QEMU CPU median and maximum,
QEMU run-delay p95 and maximum, `load1` maximum, minimum CPU idle and steal. They are
also set against the three valid original 4096-B attempts. Other resident processes,
such as the Claude Code process, are listed from the snapshots. C3 is for
interpretation only. It does not change validity, because the existing gate (drift,
gap, N8) is already the registered stall screen.

If V, C1 or C2 fails, the attempts are still reported individually, but the Q
comparison is reported as **not evaluable**.

## 7. What is computed (defined now)

The metric definitions are those of `scripts/analyse.py`, run as
`python3 scripts/analyse.py --schedule supplementary_4096/schedule.csv --out supplementary_4096`:

- **Goodput:** host-received, the mean of the iperf per-second rows with
  3 ≤ t_start < 60 s (host clock).
- **Guest state:** the `[3,60)` guest-tick window: `PEND_BYTES`, `NO_PENDING` and
  queue-pending fractions, `snd_buf` median, `snd_queuelen` max and median, windowed
  queue refusals and byte waits, pbufs per write, guest/host clock ratio, ping and
  `hostmon`.

The schedule uses pair id `S1`, so the registered GO/STOP rule (defined over pairs `1`
and `2` of the four-cell design) evaluates nothing here. The `evaluation`/`verdict`
block that `analyse.py` writes to `supplementary_4096/processed/summary.json` is a
by-product of reusing the script and is **not applicable**.

**Descriptive comparison (registered now, n = 1 per arm, not a statistical test):**
- R_sup = goodput(`qpilot_sup_A2_1`) / goodput(`qpilot_sup_A1_1`).
- The G3-style screen, using the pilot's registered tolerance, is reported as met or
  not met: |R_sup − 1| ≤ 0.20, and queue-pending fraction ≤ 0.05 in both attempts. It
  is descriptive and never feeds the original verdict.
- Cross-write-size reading: R_sup (and the original pair-1 A2/A1 = 0.997) is set
  against the original small-write A4/A3 = 1.879 and 1.796. The large-write response
  is described as "substantially smaller" only if the pair is comparison-evaluable and
  R_sup is within [0.80, 1.20], i.e. inside the registered G3 band while both
  small-write ratios are at or above the registered G2 threshold 1.20. Even then, the
  small-write ratios come from the earlier session with VS Code resident. The
  cross-write-size comparison is therefore **not host-controlled**, and is reported
  that way.

No significance, confidence interval or effect size is computed from one attempt per
arm.

## 8. Changes made for this supplement

- New: this file, `schedule.csv`, and `host_env_snapshot.sh` (read-only process and
  environment snapshot for C1/C2; it kills nothing).
- No change to firmware, images, harness, gate, analysis code, thresholds, netem
  settings, or the original pilot's files.
