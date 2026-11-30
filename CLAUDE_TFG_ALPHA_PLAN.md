# TFG Alpha: resume the formal benchmark and produce a complete thesis draft

## Goal and scope

Continue the existing RT-Thread/lwIP project toward a complete, reviewable undergraduate TFG draft. The goal is a defensible engineering thesis with reproducible measurements, a clear account of the implementation, and conclusions supported by the evidence. Do not make new theory or another exploratory discovery a prerequisite.

All experiments remain in the existing QEMU/VirtualBox environment. Real hardware, a different TCP stack, new congestion/loss studies, new write-size factors, and further queue-count exploration are outside this handoff.

Execute the available stages below. Ordinary implementation decisions, the prospective amendments specified here, local branches, relevant local commits, analysis, and thesis drafting are part of the task. Do not stop after writing another plan. If a concrete execution dependency blocks measurements, complete the available analysis and writing and identify that dependency precisely. Do not push, publish, contact anyone, change system privileges, or terminate unrelated processes under this handoff.

## Evidence behind this handoff

The remote repository was inspected on 2026-11-30:

- Repository: `pitpapan/NetworkPerfomance`.
- Actual formal branch name: `clean-benchmark`.
- Inspected commit: `23e7c1fb66f1a29ccde7e99e6267d08e6dc118f3`.
- Remote branches returned: `clean-benchmark`, `main`, and `procotol`.
- GitHub could not resolve the reported local audit commit `2733eeb`.

This is a remote snapshot, not an inventory of your current local checkout. Inspect local evidence before deciding what remains to be done. The user reports that the closed queue-count study ends at audit `2733eeb`, its original verdict is `INCONCLUSIVE`, and its two supplementary runs remain `INVALID`. Verify those statements locally; retain their original classifications.

The remote formal matrix contains the following registered work:

| Set | Conditions | Cells | Repetitions per cell | Planned repetitions |
|---|---|---:|---:|---:|
| Main | S = 8196, 16384, 32768; configured delay = 50, 100, 200, 500 ms | 12 | 6 | 72 |
| Platform | Same three S values; configured delay = 0 ms | 3 | 6 | 18 |
| Pinning control | STOCK = 8196/22/40 versus PINNED = 8196/44/44; delay = 50 and 500 ms | 4 | 6 | 24 |
| Total | | 19 | | 114 |

These are planned accepted repetitions; invalid attempts remain separate records. All remote matrix rows are `pending`. Do not infer that unpublished local formal data are absent.

The formal settings already recorded are a nominal 60-second run, a 3-second discard, a 20 ms sampling interval, and 4096-byte application writes. Main/platform builds pin `TCP_SND_QUEUELEN` and `MEMP_NUM_TCP_SEG` at 44/44. The pinning-control STOCK arm retains its own registered values.

The design explicitly excludes a fitted eta/Delta model. Do not import a mandatory Delta fit, cross-clock decomposition, or elasticity study from earlier chat suggestions.

## Stage 1 — Establish and preserve the local baseline

- [ ] Locate the existing checkout. Read applicable `AGENTS.md` and `CLAUDE.md` instructions and inspect `git status`, local/remote refs, recent commits, and existing worktrees. Record the local formal head and its relationship to the inspected remote commit.
- [ ] Inspect the local queue-count branch and `2733eeb`, if available. Read its `final_audit.md`, protocol amendments, tests, harness, tracked patches, and supplementary report. Use the files, not the pasted chat summary, as the local evidence.
- [ ] Check for existing formal results and later protocol amendments. If they exist, preserve them and identify their protocol versions. Do not silently relabel old formal observations under a new protocol or mix incompatible versions.
- [ ] Create or reuse a clean working branch named `thesis/alpha` from the latest verified local `clean-benchmark` baseline. Do not reset the local branch to the older remote SHA. If the current checkout contains unrelated changes, use a separate worktree rather than discarding, overwriting, or silently stashing them.
- [ ] Preserve the ignored dependencies before changing checkout/worktree. In particular, inspect `bsp/qemu-vexpress-a9/packages/netutils-latest/iperf/iperf.c`, its expected upstream revision, and the three instrumentation hooks. Preserve the required source/patches and checksums. A fresh worktree does not automatically contain ignored packages or `sd.bin`.

Selectively reuse reviewed general harness fixes from the exploratory branch: console parsing, correct process identification, stop control, and dependency reconstruction. Do not merge its whole experimental configuration, 32-byte workload, segment-pool setting, queue diagnostics, or GO/STOP logic into the formal campaign.

Expected result: a documented local baseline, preserved historical evidence, and an Alpha working branch whose dependencies are reproducible. Use the existing evidence documents for this record; avoid creating a parallel project-history system.

## Stage 2 — Make one prospective formal-protocol amendment

Read these files together before editing:

```text
CLAUDE.md
docs/tfg_evidence/00_project_state.md
docs/tfg_evidence/06_thesis_candidates.md
docs/tfg_evidence/07_reproduction_notes.md
docs/tfg_evidence/08_design_rationale.md
docs/tfg_evidence/11_open_problems.md
docs/tfg_evidence/13_pilot_20ms.md
docs/tfg_evidence/HANDOFF.md
bsp/qemu-vexpress-a9/experiment/manifest.yaml
bsp/qemu-vexpress-a9/experiment/run_matrix.csv
```

Create a concise dated amendment, for example `bsp/qemu-vexpress-a9/experiment/alpha_protocol.md`, and reconcile the current manifest and current-state documents with it. Preserve append-only history and previous decisions. Commit the protocol before collecting new formal observations.

After this amendment, begin drafting the introduction, background, implementation, and methods immediately. Continue writing between measurement sessions; do not postpone all thesis prose until the campaign ends or create competing host load during transfer windows.

### 2.1 Research question and interpretation

Use this working scope, while preserving any registered title and identifying any mismatch with the documented proposal:

> In this RT-Thread/lwIP implementation under the specified virtualized testbed, how do configured send-buffer capacity and added path delay affect receiver goodput, what sender states are observed, and which explanations are supported or remain unresolved?

The actual instrument classifies samples in this order:

| Existing field | Exact operational meaning |
|---|---|
| `mech_app_limited` | `snd_buf > 0`: free send-buffer byte capacity is observed |
| `mech_unsent_pending` | `snd_buf == 0` and the unsent condition is true |
| `mech_ack_pending` | `snd_buf == 0` and the unsent condition is false |

Preserve raw field names and classification logic for reproducibility. Give them accurate labels in figures and prose. The second and third categories are conditional on the first category being false; they are not counts of every sample containing unsent or unacknowledged data. Use separately recorded fields for those quantities.

Do not equate free byte space with proven application-caused limitation. Separate observed states, source-based explanations, and causal conclusions. A causal conclusion can remain inconclusive while the measurements remain useful.

Narrow these specific overclaims in current summaries:

- A sampled queue high-water below the cap is sampled evidence of headroom. It does not exclude brief refusals between samples or projected-overflow refusals below the committed cap.
- `snd_queuelen` counts pbufs; it is not a segment count. The segment pool and a per-PCB pbuf queue are different resources.
- Guest sample-count consistency does not prove agreement with host wall time or the absence of platform stalls.
- A periodic timer provides a packet-independent trigger design. Actual sampling still depends on scheduling and lock acquisition.
- 32768 is the largest tested ladder value. The failure of 65536 does not establish that 32768 is the largest feasible value.
- A sampled zero is an observed zero at the instrument's resolution. It is not proof that a state never occurs.

Do not add new firmware counters merely to retain stronger wording. Restrict the claim when the current evidence is sufficient only for a narrower conclusion.

### 2.2 Close N19 prospectively

The inspected collector can accept an internally complete guest trace lasting approximately 10 seconds as nominal 60-second evidence. It checks sampling consistency inside the observed span, but lacks a minimum span check.

Use the locally audited queue-pilot implementation where appropriate. For this new formal protocol version, adopt the following explicit acceptance contract unless a later local formal amendment already supersedes it:

- Nominal guest observation remains 60 seconds, with analysis over guest-relative `[3,60)` from the first valid sample.
- The observed first-to-last valid sample span must be at least **59.0 guest seconds**, computed from recorded ticks and the recorded tick rate. A smaller span is `INVALID` with a dedicated coverage reason.
- Record nominal window bounds, actual first/last retained sample positions, retained sample count, and observed span separately. A run passing the 59-second floor can still have less than the entire nominal window observed; do not call it complete 60-second coverage.
- Retain the existing sampling-consistency and gap checks. If they remain proposals locally, prospectively freeze their current values, `GATE_DRIFT_FRAC=0.005` and `GATE_GAP_FACTOR=2`, rather than tuning them against new formal outcomes.
- Reuse the inspected dual-clock stopping rule where applicable: wait for the host data to reach the required host endpoint and for the guest to reach its nominal reporting endpoint. Always verify the resulting sample span afterward. Twelve guest iperf reports are not a substitute for checking sampler coverage.

The 59-second floor is an explicit acceptance convention, already reported for the pilot, adopted prospectively here. It is not a theorem, not proof of clock synchronization, and not a guarantee of the nominal precision objective. Do not retroactively reclassify archived pilot or exploratory data.

Before the first formal run, record a bounded stop timeout. Reuse an audited existing timeout if one exists. Otherwise use a 180-second host-elapsed watchdog for the live transfer phase; an aborted run is recorded with its actual termination/coverage failure. The timeout protects execution from hanging and is not a filter for an undesirable throughput value.

### 2.3 Define the two analysis windows explicitly

Use receiver bytes in host-relative `[3,60)` as the primary goodput metric for this prospective protocol version: bytes received in that interval times eight, divided by 57 seconds. Preserve whole-connection summaries as separate diagnostics.

Validate the receiver CSV interval boundaries and coverage. Do not assume every row is one second, mistake a final summary for an interval, omit legitimate zero-throughput rows, or fabricate values for missing rows. If existing output cannot establish the required interval, mark that metric unavailable and the required-data failure explicitly. Do not fall back silently to a whole-connection mean.

Retain guest-relative `[3,60)` state fractions as guest-clock observations. State the origin of each window. The origins and rates are not established to match in real time. A dual-clock stop and a scalar clock ratio do not align them.

Report host-only comparisons and guest-only observations. Do not calculate a precise joint-clock residual, platform latency, or causal percentage from them without independent alignment evidence. Clock-synchronization development is outside Alpha unless the locally approved research question demonstrably requires it and a bounded correction is available.

The CSV's legacy `rtt_ms` factor names denote configured added delay in this setup. Label that factor accurately; configured 0 ms means no added netem delay, not physically zero RTT. Record any measured RTT separately with its method.

### 2.4 Preserve the registered campaign and validity policy

- Keep the 19 cells, six accepted repetitions per cell, original factors, and registered main/platform/pinning separation.
- Generate a reproducible schedule from the actual matrix. Preserve build blocking, randomized delay order within blocks, the recorded seed, and the pinning control's intended interleaving. Do not reorder after seeing outcomes.
- `VALID_NORMAL` and `VALID_ANOMALOUS` both enter primary aggregates and count toward the repetition target.
- A throughput-collapse detector flag alone does not make a mechanically compliant formal run invalid. Do not transplant the queue-pilot exclusion policy.
- An `INVALID` attempt has at most one replacement, with a new run ID. Keep both records. A second invalid attempt stops automatic retry and returns the decision to the coordinator; there is no automatic third attempt.
- Do not replace an anomalous valid observation, add repetitions to obtain an expected result, or require a positive effect to complete a cell.

If local formal observations predate this amendment, retain their original definitions and analyze protocol versions separately unless an explicit, justified compatibility argument supports combining them.

## Stage 3 — Finish only the execution and analysis support that is missing

Inspect and reuse these components:

```text
bsp/qemu-vexpress-a9/experiment/scripts/collect_run_meta.sh
bsp/qemu-vexpress-a9/experiment/scripts/compute_discard_windowed_mechfrac.py
bsp/qemu-vexpress-a9/experiment/scripts/interval_gate.py
bsp/qemu-vexpress-a9/experiment/scripts/hostmon.py
bsp/qemu-vexpress-a9/experiment/scripts/set_config.sh
bsp/qemu-vexpress-a9/experiment/scripts/set_netem.sh
bsp/qemu-vexpress-a9/experiment/scripts/dump_macros.sh
bsp/qemu-vexpress-a9/applications/instr.c
```

The public `b1_capture_run.sh` is a historical capture script with a specific `/tmp/claude-*` dependency, a 100 ms interval, a 92-second sleep, and optional artificial load. It is not a formal campaign runner. The historical `analyse_pinning_control.py` also has temporary-directory assumptions. Do not invoke either unchanged as the formal pipeline.

Create or adapt the smallest tracked runner and analysis entry points necessary. Example names, only if equivalents do not already exist locally, are `run_formal.py` and `analyse_formal.py` in the existing scripts directory. Avoid a new orchestration framework.

Required behavior:

- [ ] Read settings and identity from the manifest/matrix. Explicitly set and verify `instr_interval 20`; the inspected firmware default is 100 ms.
- [ ] Verify build macros, boot configuration, firmware hash, application write size, required hooks, and sampler tier. Preserve formal TCP socket options rather than importing exploratory ones by assumption.
- [ ] Keep each attempt's receiver capture, guest console, `instr_dump`, trace, boot banner, qdisc snapshots, host telemetry, and identity together under a unique run ID. Require the artifacts that establish validity; missing evidence must not appear as a successful zero-valued check.
- [ ] Verify the receiver connection belongs to the same attempt. Prefer a dedicated capture and exactly the intended connection over pairing multiple connections by ordinal position.
- [ ] Track the processes actually launched or explicitly verified for this attempt. Do not use the first plausible `pgrep` match as unexamined identity.
- [ ] Use `sudo -n /usr/local/sbin/tfg-set-netem <ms>` as required by the project. Reconcile the older `set_netem.sh` implementation with that interface. Verify the actual permitted 0-ms qdisc representation; literal matching of `delay 0ms` is not evidence that the path works.
- [ ] Capture and verify the intended qdisc before and after the run. If qdisc statistics are cumulative across attempts, use documented deltas or a verified reset rather than attributing old drops to a new run.
- [ ] Preserve the existing append-only attempt records and resume semantics. Distinguish completed-invalid attempts from successfully filled repetition slots. Never overwrite a previous run ID or use `--force` to replace its evidence.
- [ ] Keep archived inputs and their old derived outputs unchanged. Apply changed analysis to new outputs with explicit protocol versions.

Ensure a clean checkout can reconstruct the needed ignored iperf changes from a tracked patch or script against the recorded upstream revision. Do not commit generated firmware or an entire dependency tree merely to avoid documenting reconstruction.

### Bounded verification

Reuse local tests and archived fixtures. Add only checks that address the actual measurement risks:

1. An internally complete but short guest trace fails the new span rule; a qualifying trace passes; a truncated trace still fails completeness. Check the 59-second boundary using the recorded tick rate.
2. A complete host window reproduces direct byte/time arithmetic, including legitimate zero intervals. Missing coverage or a misleading last row cannot pass as complete evidence.
3. The real formal collector retains a compliant collapse as `VALID_ANOMALOUS`; protocol failures remain `INVALID`. Existing records do not change classification.
4. Run identity, required artifacts, and resume behavior prevent connection mismatch and duplicate attempt replacement. Use one representative end-to-end fixture rather than a new generic test framework.

Perform at most two initial live readiness runs, outside the formal repetitions: L2 with 0 ms added delay and L2 with 500 ms added delay. These exercise the zero-delay path, fast-transfer capture, and the delayed-transfer stop/coverage path. Reuse equivalent already documented local readiness evidence if it applies to the final runner and protocol.

A failed readiness run permits one targeted correction and one repeat for that readiness condition. Continued failure stops live launch and produces a precise blocker report. Do not turn readiness into another open-ended pilot. Freeze any necessary correction before formal measurements.

Check `tap0` on the actual host. Its old B5 issue entry does not establish its current state. If it is absent and existing permissions cannot create it, request only the necessary manual privileged step, while completing all available offline work. Do not seek or automate a password or modify sudoers.

## Stage 4 — Execute the registered formal campaign

- [ ] Confirm the final protocol, schedule, scripts, dependency patches, and relevant source changes are committed before the first formal measurement. Record protocol commit and firmware identity per run; later data/documentation commits need not change the fixed firmware identity.
- [ ] Run the remaining registered schedule sequentially. During transfer windows, reserve the measurement host for the capture and its required lightweight monitoring: no concurrent builds, analyses, additional benchmarks, or netem changes.
- [ ] Check the actual host state without assuming that VS Code caused the historical stalls. Any cleanup must be limited to identified processes within the task's existing authorization.
- [ ] Apply the predeclared validity and replacement rules. Retain anomalies and failures. On a second invalid attempt, suspend automatic retry; the coordinator may diagnose the concrete failure and continue unaffected scheduled work only when justified, without allocating an unregistered third attempt.
- [ ] Write checkpoints with completed slots, attempts used, invalid reasons, anomalous observations, and remaining work. Persist raw evidence before analysis and record incomplete attempts after interruption.

If a systemic infrastructure failure prevents progress, stop further live attempts, preserve all records, and proceed to the available analysis and Alpha writing. Do not investigate the root cause of VirtualBox stalls indefinitely. State which results remain unavailable and what exact dependency blocks them.

## Stage 5 — Produce the formal analysis

Use the current protocol and run IDs as the analysis contract. Historical pilot scripts are reusable components only after checking their assumptions; some group by file order, use whole-run aggregates, or filter false-valued goodput entries. A valid zero is data, not a missing value.

For each cell, report:

- Planned repetitions; actual attempts; counts of `VALID_NORMAL`, `VALID_ANOMALOUS`, `INVALID`, and missing slots.
- Individual run goodputs and the registered mean, standard deviation, coefficient of variation where defined, minimum, and maximum.
- Guest-window category counts and denominators, per-run fractions, and variation across runs. Use runs as the replication unit; thousands of temporally related samples are not thousands of independent experimental repetitions.
- Relevant sampled queue headroom, buffer occupancy, window variables, and unsent/in-flight observations, with their actual sampling window specified. Distinguish whole-run maxima from post-discard summaries.
- Any unresolved interpretation or measurement limitation affecting that cell.

Use a small set of readable plots: goodput across added delay and buffer levels; sampled state fractions; and separate platform/pinning comparisons. Show the individual repetitions and retain valid anomalies. State whether the nominal precision objective was achieved; do not assert it solely because six repetitions were planned. Do not add hypothesis tests outside the registered analysis just to obtain a stronger claim.

The platform set characterizes this virtualized testbed. It does not estimate real Cortex-A9 hardware capacity. A small observed pinning difference is not proof of equivalence without an equivalence design. Zero sampled retransmission activity is not proof that no retransmission occurred.

Integrate the closed queue-count study as a separate, source-checked counterexample to interpreting free byte capacity as application causation. Preserve `INCONCLUSIVE`, the supplementary invalid classifications, and the distinction between guest-only refusal evidence and host-only goodput effects. Do not count these observations as formal repetitions.

Make this evidence locatable from the Alpha deliverable: either selectively include the audited report and the evidence actually cited, with provenance, or identify the exact retained commit and paths with reproducible `git show <commit>:<path>` retrieval instructions. Do not cite an exploratory path as though it exists in the Alpha checkout when it exists only on another branch.

## Stage 6 — Write and audit the Alpha thesis

Use the existing thesis source/template if present locally. Otherwise create `docs/tfg_alpha/thesis_alpha.md`, plus a short status/claims table in that directory. Do not invent institutional formatting rules or a supervisor-approved title that is not in the repository.

Write substantive text for every chapter:

1. Problem, scope, objectives, and the practical value of examining this embedded networking implementation.
2. Necessary TCP/lwIP/RTOS background and related work, with sources actually checked.
3. Implementation: the instrument, access to connection state, locking, sampling, dependency patches, and reproducibility.
4. Experimental method: factors, controls, configurations, schedule, clocks, coverage, validity, and replacement rules.
5. Actual results, clearly separating formal measurements, prior pilots, and the closed exploratory study.
6. Discussion: what the results support, alternative explanations, and the limits of attribution.
7. Limitations: virtualization, sampling resolution, observation windows, configuration scope, and incomplete evidence where applicable.
8. Conclusions tied to the objectives, references, and concise reproduction instructions.

Record each main claim with its evidence paths/run IDs and status: `VERIFIED`, `SUPPORTED`, `INCONCLUSIVE`, or `REJECTED`. Identify which claims are measurements, source deductions, or interpretations. Do not present a known formula, accounting identity, or documented lwIP mechanism as a new theory.

Reconcile only current summaries that contradict verified source or later evidence: `00_project_state.md`, `06_thesis_candidates.md`, `HANDOFF.md`, relevant parts of `08_design_rationale.md`, and the live problem register. Keep historical session logs append-only; record supersession rather than rewriting the past.

Perform one final read-only evidence review focused on consequential claims and the changed measurement path. If it identifies a concrete defect, fix that defect and recheck the affected result. Do not restart a general historical audit or another exploration cycle.

## Completion report

Report these items explicitly:

- Working branch and relevant commits; whether any local evidence was unavailable.
- Protocol changes and their prospective scope.
- Measurement coverage: completed versus planned cells/repetitions, invalid/anomalous counts, and any exhausted replacement slots.
- Paths to the thesis draft, results, plots, and reproduction instructions.
- Conclusions established, conclusions still inconclusive, and claims deliberately narrowed for lack of evidence.
- Remaining concrete blockers for a defensible final submission.

Use `ALPHA_COMPLETE` only when a complete substantive draft and its required experimental analysis are available. If material measurements remain blocked, use `ALPHA_PARTIAL` and identify exactly which results/claims are missing. An honest partial draft is useful, but it must not be reported as a completed research study or as guaranteed to pass a defence.

## Repository references inspected for this handoff

All links below are pinned to the reviewed remote commit. Local later amendments must be inspected separately.

- [Project instructions](https://github.com/pitpapan/NetworkPerfomance/blob/23e7c1fb66f1a29ccde7e99e6267d08e6dc118f3/CLAUDE.md)
- [Design rationale](https://github.com/pitpapan/NetworkPerfomance/blob/23e7c1fb66f1a29ccde7e99e6267d08e6dc118f3/docs/tfg_evidence/08_design_rationale.md)
- [Open problems, including N19](https://github.com/pitpapan/NetworkPerfomance/blob/23e7c1fb66f1a29ccde7e99e6267d08e6dc118f3/docs/tfg_evidence/11_open_problems.md)
- [Formal manifest](https://github.com/pitpapan/NetworkPerfomance/blob/23e7c1fb66f1a29ccde7e99e6267d08e6dc118f3/bsp/qemu-vexpress-a9/experiment/manifest.yaml)
- [Formal matrix](https://github.com/pitpapan/NetworkPerfomance/blob/23e7c1fb66f1a29ccde7e99e6267d08e6dc118f3/bsp/qemu-vexpress-a9/experiment/run_matrix.csv)
- [Formal collector](https://github.com/pitpapan/NetworkPerfomance/blob/23e7c1fb66f1a29ccde7e99e6267d08e6dc118f3/bsp/qemu-vexpress-a9/experiment/scripts/collect_run_meta.sh)
- [Windowed state analysis](https://github.com/pitpapan/NetworkPerfomance/blob/23e7c1fb66f1a29ccde7e99e6267d08e6dc118f3/bsp/qemu-vexpress-a9/experiment/scripts/compute_discard_windowed_mechfrac.py)
- [Sampler implementation](https://github.com/pitpapan/NetworkPerfomance/blob/23e7c1fb66f1a29ccde7e99e6267d08e6dc118f3/bsp/qemu-vexpress-a9/applications/instr.c)
- [Historical B1 runner](https://github.com/pitpapan/NetworkPerfomance/blob/23e7c1fb66f1a29ccde7e99e6267d08e6dc118f3/bsp/qemu-vexpress-a9/experiment/scripts/b1_capture_run.sh)
- [Existing netem setter](https://github.com/pitpapan/NetworkPerfomance/blob/23e7c1fb66f1a29ccde7e99e6267d08e6dc118f3/bsp/qemu-vexpress-a9/experiment/scripts/set_netem.sh)
