# 10 — Session Log

Append one entry per session, before commit. Never rewrite past entries; if
something is superseded, say so in a later entry and in `05`.

> Numbering note: this file is `10` and `11_open_problems.md` is `11`, as
> specified. The Phase 0 measurement archive that briefly occupied `10` was
> renumbered to `12_phase0_measurements.md` in the same session that created
> this file; the only inbound reference (`05` row 6) was updated. No other
> document ever cited it as `10`.

## Template

### YYYY-MM-DD — <one-line goal>
Commits: <hashes>
Done:
  - <what was completed>
Found (not sought):
  - <anything discovered incidentally — hazards, bugs, wrong
     assumptions in the archive>
Failed / blocked:
  - <what did not work, and why>
Decisions taken:
  - <design decisions, with the reasoning, not just the outcome>
Still unknown after this session:
  - <carried to 11>

---

### 2026-09-29 — Replace the `tcp_poll` sampler and de-risk it
Commits: `a1646d5`
Done:
  - Read and audited the whole evidence archive against source, build output and
    the live console left running from the prior session.
  - Replaced the `tcp_poll`-chained sampler with an RT-Thread periodic soft timer
    (`RT_TIMER_FLAG_SOFT_TIMER | RT_TIMER_FLAG_PERIODIC`), created once at
    `INIT_APP_EXPORT`. Removed the `pcb->poll` chaining entirely.
  - Safe-shutdown tests: clean `iperf --stop`, host server `SIGKILL`ed
    mid-transfer, four consecutive attach/detach cycles. All three passed with no
    crash and `stale_count` 0.
  - Validation run at L0 / 50 ms: `sample_count` 319 against 319 expected, exact.
  - Interleaved OFF/FLOOR/FULL, two cycles, reported as numbers only.
Found (not sought):
  - `08_design_rationale.md` contained **no sampler design at all**. The sampler
    had been built from a specification that existed only in a chat message,
    while `02` Event 18 simultaneously stated no periodic sampler had been
    designed. Written in properly the next session.
  - The old `instr_detach_client_socket()` re-resolved `fd`→`pcb` and **returned
    early when that failed**, leaving instrumentation installed in `pcb->poll`.
    Resolution fails exactly during abrupt teardown, i.e. when detach matters.
  - `07_reproduction_notes.md` named a stale HEAD; `05` rows 6 and 7 restated the
    very values and schemes they existed to retire.
  - The host was running `iperf3 --server`, which the netutils client cannot talk
    to, and the live QEMU was running stale `STOCK` firmware while the on-disk ELF
    was `L0`.
Failed / blocked:
  - 500 ms validation not run: `tc` required an interactive sudo password.
Decisions taken:
  - Remove `pcb->poll` chaining rather than port it. Not touching lwIP's callback
    at all is a stronger "no data-path modification" guarantee than chaining, and
    it deletes the early-return bug above.
  - Validate the saved pcb by `tcp_active_pcbs` membership **and** the
    local/remote port pair. Membership alone is insufficient because a freed
    pcb's memp block can be recycled for a different connection at the same
    address, which would silently mix another connection's state into the run.
  - Make `off` skip starting the timer entirely instead of returning early from
    the callback, so the OFF arm is a true no-instrument baseline.
  - Allow a runtime tier inside a `WALK=1` build, deviating from the
    compile-time-only spec, because rebuilding per tier puts a boot-to-boot
    confound on a small-effect perturbation question.
Still unknown after this session:
  - Timer behaviour at 500 ms; whether the pcb-recycling guard works; whether the
    FULL tier ever produces non-zero output. All carried to `11`.

---

### 2026-09-30 — Complete Phase 0 measurement; decide nothing
Commits: `ea1963c`, `43c59ad`, `5719b39` (plus the follow-up that corrected this line)
Done:
  - **G1 archive integrity.** `05` rows 6 and 7 rewritten to point at
    `manifest.yaml` / `run_matrix.csv` instead of restating values, with a
    standing rule added at the top of that table. `07`'s HEAD hash removed in
    favour of instructions for obtaining it, likewise the stale line counts and
    build-size figures. The validated sampler design written into `08`, including
    the `tcp_poll` and `tcp_sent` rejections.
  - **G2 500 ms validation.** 647/647 samples, `gap_min == gap_max == 10` ticks.
  - **G3a variance and tier perturbation**, 24 runs interleaved in one boot.
    Run-to-run variance from the unsampled arm: SD 3450 bit/s, CV 0.28 %.
  - **G3b interval sweep**, 30 runs, 10/20/50/100/500 ms. Timing exact 30/30.
  - **G4/G3c transients and `unsent`**, 90 s traced runs plus 20 s fine-interval
    companions at four RTT points at both L0 and L2.
  - **G5** mechanism-classification statistic implemented (parameter-free).
  - **G6** pinning control, STOCK vs PINNED, interleaved by build.
  - Instrumentation additions: timing self-check (`gap_min/max_ticks`), `nrtx`
    activity counters, `unacked` accounting, `snd_buf_sum`, and a per-sample
    trace ring with an `instr_trace` CSV dump.
Found (not sought):
  - **Sporadic multi-second throughput collapses**, not a startup transient, are
    the dominant per-run error source. Examples: an interval at 11 680 bit/s
    (3.6 % of steady) at L0/200 ms, and a run whose final four intervals fell to
    1038k/721k/581k/841k. Distributed through runs, with full-rate intervals
    either side. A discard window does not address these.
  - **`snd_buf_low_count` at the 1024-byte default is degenerate**: 318/319 and
    647/647, i.e. ~1.00 at every cell, because `snd_buf` sits at exactly 0
    essentially always at L0. Motivated G5.
  - **`cwnd` keeps growing long after throughput saturates** — at L0/50 ms it is
    still climbing through 31 549 at t = 1.4 s while throughput has been at its
    steady value since t = 1 s.
  - **Transient length is not independent of `TCP_SND_BUF`.** At 500 ms, L0
    reaches full rate by host interval 1 but L2 needs interval 2 (20 % → 77 % →
    100 %). This was listed as ASSUMED independent.
  - **One genuine timing mismatch**, the only one in ~120 runs: `g4_L2_r200_i10`,
    FULL tier at a 1-tick (10 ms) interval at L2, lost 9 of 2122 expected samples
    with `gap_max` 2 and `stale_count` 0. The timer skipped ticks; the target was
    always valid.
  - A steady-state rule of the form "all later intervals within ±5 %" is
    **unusable** on this platform — the late dips falsify it, so it returned no
    answer at all for two cells whose transient is under 2 s.
  - `unsent_bytes_max` is 4100 at L0 but 24 008 – 28 672 at L2, and `snd_queuelen`
    high-water rises from 10–13 to 30–31. Still far below the pinned 44.
Failed / blocked:
  - The execution tooling (Bash, and briefly Edit) became unavailable mid-session
    for several minutes with a server-side classifier error. Cost one analysis
    pass, which was redone. No data lost.
  - The first `git add` of the P0-C commit silently added nothing because a
    relative `experiment` pathspec did not exist from the repository root. Caught
    and redone; worth remembering that `git add -A a b` aborts wholesale on a bad
    pathspec.
Decisions taken:
  - Drive netem through `sudo -n /usr/local/sbin/tfg-set-netem` and verify
    `tc qdisc show dev tap0` after **every** change, because "wrong netem delay
    was active" is an enumerated validity gate — a silently unapplied delay
    produces a bad number that looks valid.
  - Use `iperf -y C` CSV on the receiver. The human format's 3 significant figures
    cannot resolve a sub-1 % perturbation question at all.
  - Judge perturbation on medians and on a physical-consistency check rather than
    on raw means. In the raw means FULL sits below FLOOR although FULL does
    strictly more work, which is impossible for a real cost and therefore proves
    the differences are noise without needing any run excluded.
  - Make G5's statistic a three-way mechanism classification
    (`mech_app_limited` / `mech_unsent_pending` / `mech_ack_pending`) rather than
    a histogram. It maps one-to-one onto the three alternatives the research
    question names, and its only comparisons are against exact zero and a null
    pointer, so it introduces no parameter. Retained the legacy 1024 threshold
    unchanged for comparability.
  - Keep the per-sample trace ring's 1024 slots described as a capacity bound on
    printable history, not an experimental parameter, since the accumulators
    always cover the whole run regardless of wrapping.
Still unknown after this session:
  - Everything in `11`, in particular the cause of the sporadic collapses, which
    is now the largest threat to the Phase 1 dataset.

---

### 2026-10-01/06 — De-risk Phase 1: B1 cause, N8 gate, B2 pipeline, N3 ladder (in progress)
Commits: `4ab87bf` (B1 capture + N8 draft, prior stage), plus this session's commits
Done so far:
  - **B1 investigated and CLASSIFIED `SUPPORTED_PLATFORM_STALL`.** Discovered the
    measurement host is itself a 2-vCPU VirtualBox VM. Added `hostmon.py`
    (1 Hz `/proc` sampler, ~1 % overhead) and ran a pre-declared 10-run budget
    (5 IDLE + 5 LOADED) at L0/200 ms. Zero collapses in 460 idle intervals;
    collapses in 5/5 loaded runs, reproducing the archived shape and magnitude
    exactly. Full write-up in `12`.
  - **N8: a defensible per-interval gate designed, tested, and documented.**
    `interval_gate.py`. Perfect separation on the only intervention-labelled data
    (B1's own arms); 1.1 % flag rate on the rest of the archive with no
    disproportionate flagging by RTT or ladder point.
Found (not sought):
  - The working hypothesis's sharpest proposed discriminator — guest timer slip
    (`gap_max` > nominal) concurrent with a collapse — does **not** hold. All 5
    loaded runs had exactly nominal `gap_max`; a clean idle run had a 1-tick slip
    with zero throughput effect. Guest timer slip and throughput collapse are
    independent; retracted rather than kept.
  - A flat per-second band for N8 is structurally wrong, not just untuned:
    throughput is quantized in integer send-window cycles per second, so an
    *undisturbed* 500 ms run legitimately takes values as low as 50–61 % of its
    own median. Any band above ~50 % would be silently stricter at low-RTT cells
    than at high-RTT ones. Fixed by binning before comparing, which removes the
    cell-dependence structurally.
  - `collect_run_meta.sh`'s field list is missing **19** scalar fields against the
    current 28-field `instr_dump` schema (not "~12" as `11` previously estimated),
    and has no timing-drift gate, no N8 integration, and no COMPLETE/resume
    semantics. Confirmed by diff before starting B2.
Decisions taken:
  - Declare the B1 capture budget (10 runs, 5+5) *before* starting, per the
    brief's stopping-condition requirement, specifically to prevent capture
    attempts from consuming the whole session if B1 did not reproduce on demand.
    It reproduced within budget.
  - Retract the timer-slip discriminator rather than quietly dropping it, because
    the brief named it as "the single sharpest discriminator available" and a
    future session re-deriving it from `g3a_6_full` alone would repeat the same
    wrong inference.
  - Choose N8's band (0.80) from a sensitivity table reported in full, with the
    quantization bound derived from clean-run structure *before* any collapse
    label was consulted — so the binning requirement is not fitted to the
    labels, only the final band value is chosen with them in view, and that
    choice is shown as a table rather than collapsed to the one number used.
Still unknown after this session (so far):
  - Whether B1's loaded-arm mechanism explains every historical collapse (no
    telemetry existed before this capture — ASSUMED for historical runs).
  - Whether anything beyond host-CPU contention contributes (VirtualBox layer,
    TAP scheduling, QEMU-internal timer/IO were not independently instrumented).
  - The unexplained second dip cluster in every loaded run (t≈39–55 s), which
    carries a different telemetry signature than the first.
  - B2 and N3, not yet started as of this entry.

---

### 2026-10-06 — Bootstrap persistent orchestration workflow (no new measurements)
Commits: (pending, this entry)
Done:
  - Reconstructed current state from the repository rather than from any
    prior conversation: HEAD `83e2c1f` on `clean-benchmark`, 7 commits ahead
    of `origin/clean-benchmark`, one pre-existing uncommitted modification
    (`experiment/scripts/collect_run_meta.sh`, +315/-71, see below).
  - Confirmed `08_design_rationale.md`, `00_project_state.md`,
    `manifest.yaml`, `run_matrix.csv` and `HANDOFF.md` agree on the current
    mechanism-attribution framing, the 19-cell matrix (12 main + 3 platform
    + 4 pinctl), and that every `tbd_from_pilot` field (`repetitions`,
    `run_duration_s`, `discard_interval_s`, `sampling_interval_ms`,
    `snd_buf_low_threshold`) is still `null`. No conflict found between
    these files; none resolved, none invented.
  - Verified model-routing capability for the requested agent roster on the
    installed Claude Code 2.1.285: `claude-sonnet-5`, `claude-sonnet-4-5`
    and `claude-opus-5-5` are all selectable (`--model <id>`, confirmed via
    `--output-format json` → `modelUsage`/`canonicalModel` echoing the
    requested id unchanged for all three). The `--effort` flag and a
    per-model `effortLevel` key in `~/.claude/settings.json` both exist as
    real mechanisms; whether per-agent `effort:` frontmatter inside
    `.claude/agents/*.md` is actually honored per-invocation was **not**
    independently verified and is recorded as such in the new `CLAUDE.md`.
  - Installed `.claude/agents/{experiment-engineer,campaign-runner,
    evidence-auditor,thesis-writer}.md` (none existed before) and a new
    root `CLAUDE.md` indexing the source-of-truth files, model routing,
    role boundaries, measurement-resource discipline, and Git/thesis rules.
    Did not touch `~/.claude/settings.json` (account-wide, out of scope).
Found (not sought):
  - `experiment/scripts/collect_run_meta.sh` has an uncommitted, syntactically
    valid (`bash -n` clean) rewrite already sitting in the working tree —
    resume-safety (`.complete` markers, `--force`), a `--host-csv`/N8
    interval-gate integration (`GATE_DRIFT_FRAC`/`GATE_GAP_FACTOR`/`N8_*`
    env-overridable PROPOSAL constants), and a `--boot-banner` compiled-config
    cross-check. This directly addresses blocking item B2 in `11`, but the
    most recent session-log entry above (2026-10-01/06) still says "B2 ...
    not yet started as of this entry." The work is real but was never
    logged, never committed, and its N8 parameters are explicitly marked
    PROPOSAL in its own header comment — it has **not** been run end to end
    (`experiment/results.csv` still does not exist) and is not claimed
    complete by this entry. Left exactly as found; not reviewed line-by-line
    and not committed, per this session's bootstrap-only scope.
  - Open problem N5 (gitignored hand-applied hooks in
    `packages/netutils-latest/iperf/iperf.c`) is still live: confirmed via
    `git check-ignore` that the file is ignored
    (`bsp/qemu-vexpress-a9/.gitignore:16`) and a repo-wide search found no
    tracked patch/diff/overlay reconstructing it. No tracked reconstruction
    mechanism exists yet.
Failed / blocked: none.
Decisions taken:
  - Did not resume, review, or commit the uncommitted `collect_run_meta.sh`
    B2 work, and did not act on N8's PROPOSAL parameters or N3 (L1 runtime
    data), N9 (trace-ring size), or any other open problem, because this
    invocation is scoped to workflow bootstrap only (no new measurements,
    instrumentation changes, or freeze decisions) and the prior session's
    work on it is incomplete and unreviewed.
  - Committed the orchestration files separately from the pending
    experimental-code change, so the experimental diff's review and the
    workflow bootstrap are not conflated in one commit.
Still unknown after this session:
  - Whether the uncommitted `collect_run_meta.sh` rewrite actually works end
    to end against a real `instr_dump`/host-CSV pair — it has never been
    run. Whether N8's proposed gate parameters (`discard=3 bin=5 band=0.80
    allow=0`) should be frozen. Everything already listed as open in `11`.

---

### 2026-10-07 — B2 end-to-end review: found and fixed one blocking bug
Commits: (pending, this entry)
Done:
  - Delegated a bounded B2 review to the `experiment-engineer` agent: verify
    the uncommitted `collect_run_meta.sh` rewrite's field-schema coverage
    against `instr.c`, its `interval_gate.py`/N8 integration, its
    `--boot-banner` cross-check, and its resume/COMPLETE semantics, and do
    a real dry run against archived evidence — explicitly no new
    QEMU/iperf/netem measurement.
  - The agent found one blocking bug and verified a fix in a disposable
    scratch copy (no tracked file touched by it). Independently
    re-confirmed myself before acting: read the exact lines, reproduced the
    broken behavior with a minimal awk test, applied the one-line-pattern
    fix to the real file, then re-ran the real fixed script against the
    real archived fixtures (`raw_logs/b1_capture/b1_idle_1.json` +
    `host_idle.csv`, and `b1_load_1.json` + `host_load.csv`) in my own
    separate scratch copy — not trusting the agent's claim alone.
  - Confirmed after the fix: `b1_idle_1` with a matching `--run-id` comes
    out `valid=yes` with `sample_count=915`/`gap_max_ticks=10` correctly
    read; a deliberately mismatched `--run-id` is now correctly caught
    (previously dead code); `b1_load_1` is correctly flagged INVALID by the
    N8 gate (`per_interval_collapse`, matching the original B1 figures).
    Confirmed via `git status` that no stray data landed in the real
    `experiment/` tree from either my or the agent's testing.
Found (not sought):
  - The bug: `collect_run_meta.sh:199-200` stripped the `HEADER`/`VALUES`
    line prefix with awk's `$1=""; print substr($0,2)` idiom, which forces
    awk to rejoin `$0` with `OFS` (a space) instead of the tab the next
    line's `IFS=$'\t' read -a` depends on. Every named-field lookup
    (`sample_count`, `stale_count`, `gap_max_ticks`, `run_id`, …) silently
    returned empty, so `instr_sample_count==0` was unconditionally true:
    every run — including a perfectly clean one — would have been recorded
    INVALID with a false "sampler never fired" reason, and the bounds/
    stale/drift/run_id-mismatch gates were dead code for as long as the bug
    existed. This would have silently produced zero valid Phase 1 data
    forever without ever looking wrong at a glance (the row still gets
    written, just always INVALID).
  - Two non-blocking residuals, now `11` items N13 (no cross-check that
    `--host-conn-index` corresponds to the same repetition as
    `--instr-json` — an operator-discipline gap) and N14 (the live
    `tc`/qdisc validity path was reasoned through but not exercised against
    a real `tap0`, since QEMU was not running and none was started).
Failed / blocked: none.
Decisions taken:
  - Applied the one-line fix directly rather than routing it back through
    another delegation, because it is routine engineering judgment on
    already-authorized B2 work (not a new design/validity/attribution
    decision), and independently re-verified it myself before committing
    rather than taking the agent's scratch-copy result on faith — this is
    research-critical plumbing (it gates every future Phase 1 run), so it
    gets checked twice.
  - Committed the full `collect_run_meta.sh` change (the pre-existing B2
    rewrite plus this fix) as one unit, since the review's purpose was
    exactly to decide whether that rewrite, as a whole, is ready — it now
    is, with the fix applied.
  - Moved `11`'s B2 row to Resolved rather than leaving it Blocking, since
    its stated blocker ("never executed end to end") is now false; left
    N13/N14 as separate non-blocking items rather than folding them into
    B2's resolution note, since they are independent, trackable gaps.
Still unknown after this session:
  - Whether the live-qdisc validity path behaves correctly against a real
    `tap0` (N14) — only resolvable by an actual QEMU session. Whether N8's
    gate parameters should be frozen. Everything else already listed as
    open in `11`, including all of Phase 1's `tbd_from_pilot` fields.

---

### 2026-10-07 — Attempted Phase 1 protocol freeze: FAILED audit, do not freeze
Commits: (pending, this entry)
Done:
  - Took the recommendations in `12`'s "Proposals for the fenced
    tbd_from_pilot slots" table (repetitions=8, run_duration_s=60,
    discard_interval_s=3, sampling_interval_ms=20, retire
    snd_buf_low_threshold) plus the N8/timing-drift/retransmission gate
    parameters, and routed the freeze decision through `evidence-auditor`
    (Opus, read-only) before writing anything to `manifest.yaml` — per the
    standing workflow, "Phase 1 protocol freeze" is an explicit Opus-audit
    trigger, and a completed pilot or recommendation alone is not a freeze
    decision.
  - Audit result: **FAIL for the bundle.** Four slots supportable with
    qualification (`run_duration_s`, `discard_interval_s`,
    `sampling_interval_ms`, retiring the legacy threshold);
    `repetitions=8` INCONCLUSIVE because its precondition depends on N8;
    the N8 gate itself REJECTED as implemented.
  - **Independently reproduced the central defect myself before accepting
    it**, rather than taking the audit on faith: read `interval_gate.py`'s
    `load_connections()` and confirmed it drops any CSV row with
    `len(f) < 9`; confirmed iperf writes a zero-throughput second as
    exactly such a short row; ran `interval_gate.py check` against
    `raw_logs/p0d_g4_L0_host_iperf.csv` connection index 4 (src_port 49157,
    transfer id 5) and got `VALID`; then confirmed from the raw CSV that
    this connection's throughput jumps `196704 bps (t=2-3s)` straight to
    `11680 bps (t=10-11s)` with the 7 seconds in between existing only as
    6-field short rows the parser silently discards — a 7-second total
    stall, worse than any collapse the gate targets, invisible to it.
    Separately confirmed the trailing-bin omission
    (`range(0, len(kept)-binsec+1, binsec)` never emits a short final bin)
    by reading the loop directly. Also independently confirmed one minor
    audit finding (stale trace-ring size: `instr.c:119` already says 8192,
    not the 1024 that `11` N9 and `12` still claimed).
Found (not sought):
  - The audit also surfaced several stale/incorrect passages in `12` and
    `08` (B1 described as "unresolved" after it was classified; "not yet
    wired" after B2 wired it; a self-referential timing-drift gate
    described as proof against stalls when B1's own loaded runs show the
    guest's sample span shrinking with the outage rather than the gate
    detecting anything; an arithmetic slip in the L2/500 ms quantization
    row; unreferenced "15-25" and "roughly triples" repetition figures)
    and a candidate alternative stall detector (guest-span/host-duration
    ratio) that separated every known-disturbed run checked, including
    the three N8 misses, with a visible but narrow margin. Not adopted —
    recorded as a proposal, not a decision (see `11` B3).
Failed / blocked:
  - The freeze did not happen. This was not a failed attempt at a
    mechanical task; it is the intended outcome of the audit gate working
    as designed (Section 48: "the current hypothesis fails" / "a proposed
    mechanism is unsupported" are valid outcomes, not failures of the
    session).
Decisions taken:
  - Did not freeze any `tbd_from_pilot` field, and did not write any gate
    parameter into `manifest.yaml`, because the evidence does not support
    it yet — specifically because `repetitions=8`'s justification assumes
    collapsed runs are reliably excluded, and that assumption is now
    falsified for the specific gate that was going to do the excluding.
  - Moved B2's successor finding to a new blocking item `11` B3 rather
    than reopening B2 (B2 was specifically "the script never ran end to
    end," which is still true and resolved; B3 is "the gate the script
    wires in doesn't catch what it claims to catch," a different claim).
  - Did not adopt the guest-span/host-duration ratio detector the auditor
    found promising — that is a new validity-gate design, not a bug fix,
    and adding it is a protocol-design decision for the user/coordinator
    to make deliberately, not a by-product of fixing N8.
  - Corrected `11` N9 immediately (trivial, source-verifiable, no judgment
    call) rather than leaving a known-stale entry in a live register.
Still unknown after this session:
  - Whether fixing N8's two confirmed defects (short-row parsing,
    trailing-bin omission) is sufficient, or whether the gate needs
    further redesign once re-evaluated against the full archive including
    the previously-invisible collapses. Whether `repetitions` should
    change once N8 is fixed and the mechanism-fraction variance (never
    estimated — the auditor's point 7) is accounted for. Whether the
    guest-span/host-duration idea is worth adopting as a second detector.
    Everything else already open in `11`.

---

### 2026-10-07 — B3 fixed, audited, and hardened; B4 corrected; still no freeze
Commits: (pending, this entry)
Done:
  - Per explicit user instruction, continued B3 under the standing
    delegation contract rather than freezing or redesigning: delegated the
    full fix (short-row attribution via transfer-id map, trailing-bin
    evaluation) to `experiment-engineer`, independently reproduced the two
    before/after cases myself from raw data, then delegated a hardening
    pass (8 new synthetic regression tests, a full 105-connection
    before/after archive table, an end-to-end `collect_run_meta.sh`
    re-verification, and a recomputed B1 run 4/5 timeline) to the same
    role, then sent the whole bounded patch to `evidence-auditor` (Opus)
    per the user's explicit requirement, before touching any record.
  - Audit result: **PASS WITH QUALIFICATION.** Confirmed correct: column
    choice and attribution logic (checked against 2 real files), orphan
    handling, tail-bin arithmetic (actual length, not nominal), the 4
    exact verdict changes (reproduced by hand), collector compatibility
    (`INVALID`/`INSUFFICIENT` both reject a row). Found and required
    correcting: a stale docstring; an orphan-warning/stdout-stderr
    buffering race that could corrupt the parsed verdict under
    `collect_run_meta.sh`'s `2>&1` capture; a short-trailing-bin
    quantization risk (not present in the real archive, relevant to
    future parameter choices); an over-claimed "new finding" about
    `collect_run_meta.sh` carrying the same defect (rejected — that path
    is protected by iperf's own summary row in every real case); and
    confirmed the B4 entry's "2-4 s dip for runs 1-3" figure is wrong
    (actual: 20/35/23 s contiguous zero stretches), which also undermines
    the dilution leg of `12`'s `run_duration_s=60` reasoning.
  - Applied the two required code fixes directly (routine, well-specified,
    independently verified — not delegated): reordered the orphan warning
    after the verdict print AND added an explicit `sys.stdout.flush()`,
    because testing the ACTUAL merged `2>&1` byte stream (not just source
    line order) showed print-order alone was insufficient — Python
    block-buffers stdout but not stderr when neither is a tty, so a later
    stderr write can still win the race against an earlier, still-buffered
    stdout write. Caught this myself by testing the real merged stream
    before trusting the first fix; re-verified after the `flush()` that
    the verdict is reliably first. Fixed the stale docstring. Added a
    code comment at the B1 LOAD selftest loop explaining the two
    intentional `INSUFFICIENT`-vs-`INVALID` FAILs are tracked (B4), not a
    regression to chase.
  - Independently re-confirmed, a third time, via direct script execution
    (not the subagent's or auditor's hand computation): exactly 4 of 105
    archived connections change verdict between committed HEAD and the
    working tree, matching both prior reports exactly.
  - Corrected `11`'s B3 row, which a prior edit this session had deleted
    outright instead of moving to Resolved (the auditor caught this —
    confirmed true on inspection, fixed). Corrected B4's "2-4 s" figures.
    Updated N8 to reflect the fix instead of "carries a broken gate."
    Added N16 (short-trailing-bin risk) and N17 (the corrected, narrower
    `collect_run_meta.sh` latent risk, replacing the rejected over-claim).
    Appended a dated correction note to `12` after the proposals table
    (not rewriting the original rows) explaining the `run_duration_s`
    impact and the `discard_interval_s` caveat (`g4_L0_r200_t100`'s stall
    begins inside the 3 s discard window).
Found (not sought):
  - Same as the two prior entries' "Found" sections (B1 run 4/5
    heterogeneity, the g3a_4_floor dilution blind spot) — not repeated
    here; see B4 and N16.
Failed / blocked:
  - My first fix for the orphan-warning ordering bug (moving the `print`
    call later in source) was insufficient and I caught this myself before
    committing, by testing the actual `2>&1`-merged output rather than
    trusting source-line order. Worth remembering: stdio buffering
    behavior, not print order, determines interleaving across a pipe.
Decisions taken:
  - Did not change `selftest`'s `want="INVALID"` for B1 LOAD runs 4/5 to
    make the suite pass. The auditor offered this as one acceptable
    option; chose instead to keep the strict intervention-based label and
    document the FAIL as intentional, so the INSUFFICIENT/INVALID
    distinction (which is itself evidence, per B4) stays visible on every
    run rather than being absorbed into a passing test.
  - Did not re-tune `band`/`discard`/`bin`/`allow` to raise the 3/7
    historical-label catch rate. `g3a_4_floor` and three `g4_L0` dips are
    diluted by the `bin=5` averaging design itself, not a parsing defect;
    changing parameters now would be exactly the "retune to fit known
    examples" the user's instructions explicitly forbade.
  - Did not implement the auditor-proposed guest-span/host-duration
    detector. Still an unadopted proposal.
  - Did not freeze `repetitions`, `run_duration_s`, `discard_interval_s`,
    `sampling_interval_ms`, or any gate parameter. `12`'s correction note
    explicitly states `repetitions=8` remains unfrozen.
Still unknown after this session:
  - Whether B4 (R13/N12 implications) needs its own audit pass or further
    evidence before the next freeze attempt. Whether a corrected
    sensitivity table (post-B3-fix) would support a different `band` than
    0.80 — not computed this session, since doing so without also
    resolving B4 would freeze on an incomplete picture. Everything else
    already open in `11`, unchanged by this session except as noted above.

---

### 2026-10-07 — Freeze-readiness assessment: B4 resolved (reframed), still not freeze-ready
Commits: (pending, this entry)
Done:
  - Per explicit user instruction, completed one bounded offline
    freeze-readiness assessment: resolved B4 through existing evidence,
    established a proposed (unimplemented) scientific role for N8,
    extracted mechanism-fraction replication evidence from the existing
    archive, and reassessed all five `tbd_from_pilot` candidates
    individually.
  - Delegated the offline extraction (B1/g4 timeline reconstruction
    cross-referenced against hostmon + instr_dump, mechanism-fraction
    variance tables, existing-test run) to `experiment-engineer`, who
    wrote two new reproducible scripts
    (`analyse_b4_timeline.py`, `analyse_mechfrac_variance.py`).
    Independently re-ran both myself and reproduced the numbers exactly
    before using them, plus independently re-derived two of the most
    consequential figures by hand from raw `host_iperf`/`hostmon.csv`
    files (the discard-window overlap for `g4_L0_r200_t100`; the exact
    jiffy/ctxt counts during run 1's 22 s hostmon gap).
  - Drafted a full assessment (B4 resolution text, N8 4-way classification
    proposal, 5 freeze-candidate verdicts) and sent the complete package
    to `evidence-auditor` (Opus) before writing anything into `11`/`12`,
    per explicit instruction. Audit result: **PASS WITH QUALIFICATION** —
    the raw observations held up, but several of my own interpretations
    were wrong and required correction before persisting.
  - **Corrected my own draft before writing anything, not after**:
    independently re-verified the audit's two most consequential
    corrections myself from raw data rather than taking them on faith:
    (1) read `b1_load_1.hostmon.csv` directly and confirmed the 22 s gap's
    cumulative `/proc/stat` jiffy delta is ~15 (against an expected ~4400
    for 22 s on 2 vCPUs) and ctxt delta ~513 (against ~33000 expected) —
    this rules out my own "multi-process contention" wording (ordinary
    process-level contention would still show normal cumulative kernel
    accounting, just reattributed) and supports the audit's "the whole VM
    wasn't being scheduled" reading instead; (2) confirmed G6 PINNED's
    compiled config is literally L0 under `controls_pinned`
    (`8196/44/44`), not a separate "pinning-control-only" population as my
    own draft had wrongly characterized it — this means mechanism-fraction
    replication exists at three L0 RTT points (50/200/500 ms), not one.
  - Persisted the corrected version only: moved B4 to Resolved in `11`
    with the reframed finding ("same signature in all 5 runs, differs
    only in duration" — not "runs 4/5 are categorically different," my
    own initial framing, withdrawn); appended correction notes (not
    rewrites) to R13 and N12; updated N8's entry with the corrected policy
    proposal and the manifest-mismatch finding; appended a dated
    freeze-readiness section to `12` with the corrected mechanism-fraction
    table and all 5 candidate verdicts.
Found (not sought):
  - The audit's jiffy/ctxt-accounting finding is itself a new,
    independently-reproducible piece of evidence about B1's mechanism,
    beyond anything in the archive before this session: not "QEMU lost a
    scheduling contest," but "the measuring host's own kernel barely
    accounted for any CPU time at all during the gap," which points lower
    (VirtualBox/physical host) than R13's original framing implied.
  - My own first-draft error pattern this session: I twice reached for an
    intuitive mechanism story (host process contention; a clock-rate
    ratio) that was more dramatic-sounding and less precisely supported
    than what a careful reading of the raw counters actually shows
    (near-total absence of cumulative accounting; an additive, not
    multiplicative, guest-time gap). Worth remembering for future
    sessions: prefer the plainest reading the numbers support over the
    more narratively satisfying one.
Failed / blocked: none.
Decisions taken:
  - Did not implement the N8 classification policy, change any gate
    threshold, or touch `manifest.yaml`/`collect_run_meta.sh` — the task
    explicitly scoped this to assessment, not implementation.
  - Did not freeze `run_duration_s`, `repetitions`, or any other
    candidate. Two have a documented, specific gap (duration's rationale
    is gone; repetitions lacks a mechanism-fraction precision target and
    its exclusion precondition is unmet) rather than a patched-over
    number.
  - Resolved B4 rather than leaving it open, since the audit's own
    recommendation was to do so once the mechanism wording was corrected
    and the open mechanism-locus question was explicitly forwarded to N12
    rather than silently closed with B4.
Still unknown after this session:
  - Whether the sub-Ubuntu-kernel-layer hypothesis (VirtualBox/physical
    host) is correct — N12 remains open, now with sharper (but still not
    conclusive) evidence pointing that way. Whether/how the N8 policy
    proposal should actually be adopted, and how it would reconcile with
    `repetitions`. Everything else already open in `11`/`12`, unchanged
    except as corrected above.

---

### 2026-10-07 — Repetitions planning objective and evidence-limited n=6 (L0 only)
Commits: (pending, this entry)
Done:
  - Per explicit instruction, recorded a prospective planning objective
    (2 pp 95% t-interval half-width, per state, per stratum; replication
    unit = independent run) and applied it to the existing mechanism-fraction
    evidence rather than Phase 0 measurements retroactively redefining it.
  - Re-ran `analyse_mechfrac_variance.py` fresh (not reused from an
    earlier summary) and independently confirmed each stratum's window
    length from its own `sample_span_ticks` (G6: 21.8 s; B1 idle: 91.4 s)
    before using either number.
  - Identified 3 compatible, non-pooled strata (L0/50/200/500 ms, all at
    `interval_ms=100`), confirmed none of their 16 included runs needed a
    population-definition judgment call (all already `VALID` under every
    existing gate; B1 LOAD excluded as the deliberate intervention it is).
  - Computed `h(n) = t_(0.975,n-1) * s/sqrt(n)` per stratum for
    `mech_app_limited`, found the smallest `n` meeting 2 pp at each
    (6 / 3 / 2 for 50/200/500 ms respectively), and reported the largest
    (6) as the candidate, per instruction, rather than averaging or
    picking a convenient one.
  - Explicitly could not compute anything for `mech_unsent_pending` at any
    stratum — exactly 0 at 50 ms (structural, not noise) and
    discreteness-dominated at 200/500 ms — flagged rather than forced.
  - Specified one bounded supplementary pilot (L2/50 ms/20 ms-interval/
    60 s-duration, fixed n=6) addressing the single largest gap (zero
    `mech_*` evidence outside L0/100 ms anywhere) — recorded, not run.
  - Declined to request an Opus audit: this task does not freeze anything
    and is a fully transparent, self-checkable arithmetic calculation, not
    a protocol freeze/attribution/mechanism/contradictory-evidence
    decision under `CLAUDE.md`'s own trigger list. Self-verified instead
    (re-derived every t-value, re-ran the source script, re-checked window
    lengths independently).
Found (not sought): nothing new; this task worked entirely from already-
  verified evidence.
Failed / blocked: none.
Decisions taken:
  - Did not average or cherry-pick across the three strata's minimal-n
    values; reported the largest (6) as instructed, with the others shown
    in the same table so the per-stratum spread stays visible.
  - Did not extrapolate the L0 candidate to L1, L2, RTT=100 ms, or
    `sampling_interval_ms=20` — stated each as untested rather than
    reasoning toward a number for any of them.
  - Did not execute the proposed supplementary pilot.
  - Updated the `12` freeze-candidates table's `repetitions` row to point
    at the new section rather than duplicating the derivation there.
Still unknown after this session:
  - Whether L2's mechanism-fraction variability resembles L0's (the
    reason the proposed pilot targets L2 specifically). Whether `n=6`
    would hold up under a genuinely independent replication (this
    calculation substitutes a pilot SD and cannot guarantee that).
    Everything else already open in `11`/`12`.

---

### 2026-10-07 — Supplementary pilot authorized; BLOCKED at preflight (tap0 missing)
Commits: (pending, this entry)
Done:
  - Per explicit user authorization, planned and committed a 24-attempt
    supplementary pilot (`13_pilot_20ms.md`) addressing N18: L0/L1/L2 at
    50 ms plus L2 at 500 ms, 60 s/3 s-discard/20 ms-interval, fixed
    schedule, run IDs and L2 RTT randomization (seed 20261007) recorded
    before any measurement, committed separately (`f76c09f`) so the
    schedule's existence pre-dates any outcome.
  - Delegated preflight + attempt 1 only to `experiment-engineer`, with
    an explicit instruction to stop after one attempt for coordinator
    review before authorizing the remaining 23 — per the task's own
    "verify raw artifacts before continuing" requirement.
  - Independently verified the resulting blocker myself before accepting
    it: confirmed `tap0` does not exist; confirmed `sudo -n -l` shows only
    `tfg-set-netem` as passwordless; confirmed `tfg-set-netem`'s own
    source only operates on an *existing* tap0 (cannot create one);
    confirmed `sudo -n ip tuntap add ...` fails requiring a password.
  - Reviewed the one incidental file change (`raw_logs/build_L0.log`,
    regenerated by the mandated `set_config.sh L0` preflight-verification
    step): `.bss` grew from 130732 to 245420 bytes against an unchanged
    `.text`/`.data` and a scons "up to date" (no rebuild). Diagnosed as
    benign: the archived log pre-dates this project's later growth of
    `instr.c`'s accumulator/trace-ring fields (added across the
    2026-09-29/30 sessions, after `build_L0.log` was last archived) — the
    regenerated log is the accurate one for the current source; accepted
    and committed as a minor accuracy correction, not a regression.
Found (not sought):
  - The project's `tap0` setup has never been a tracked, reproducible
    step — shell history (read-only, not modified) shows it was always
    brought up by hand via plain interactive `sudo ip tuntap add`/
    `ip link set up`/`ip addr add`, so it does not survive a host reboot
    and every session needing real QEMU networking must expect to
    recreate it once. This was not previously recorded as a risk anywhere
    in `11`.
Failed / blocked:
  - All 24 pilot attempts: BLOCKED at preflight, before any QEMU boot
    reached an `msh` prompt. No measurement was collected; nothing was
    fabricated or approximated in its place. This is the correct,
    demonstrated-blocker stopping condition the task itself specified —
    not a failure to execute diligently.
Decisions taken:
  - Did not attempt any workaround for the missing `tap0` (no interactive
    sudo, no alternate QEMU network backend, no privilege-escalation
    request) — creating a network interface requires `CAP_NET_ADMIN` this
    session does not have, and the one approved non-interactive mechanism
    (`tfg-set-netem`) is structurally unable to create the device, only
    modify an existing one's qdisc. Recorded as `11` B5 (blocking) rather
    than silently deferred, since it blocks the entire pilot and any
    future real measurement, not just this task.
  - Did not request a sudoers change or otherwise try to resolve this
    unilaterally — that is the user's call, flagged explicitly in the
    report back to them.
Still unknown after this session:
  - Whether the pilot's 24 attempts, once `tap0` is restored, will
    actually complete without a further infrastructure gap (the
    `tmux`/`msh` control loop itself was never exercised far enough to
    confirm it reaches a working `msh` prompt end-to-end — preflight
    stopped one step before that). Everything else already open in
    `11`/`12`/`13`.

---

### 2026-10-07 — 20 ms pilot completed: 24/24 attempts, 4 strata
Commits: (pending, this entry)
Done:
  - User resolved `11` B5 interactively (`tap0` tuntap-add/link-up/addr-add,
    across two follow-up turns since the first attempt only created the
    device without bringing it up or assigning an IP — both independently
    verified by the coordinator before resuming).
  - Resumed the pilot in four checkpointed batches, each delegated to
    `experiment-engineer`, each independently re-verified by the
    coordinator from raw artifacts before authorizing the next: L0/50 ms
    (6 attempts, one duration-overrun anomaly diagnosed and retained, two
    tooling fixes derived), L1/50 ms (6, new build, boot-banner
    cross-checked), L2/50+500 ms (12, new build, RTT-interleaved per the
    pre-recorded 2026-10-07 randomization, netem verified before every
    single attempt including repeats).
  - Independently recomputed the `[3,60)`-windowed `mech_*` fractions
    myself from the raw trace files for all 24 attempts (not reused from
    either delegate's report) before writing any stratum summary.
  - Investigated two suspicious-looking whole-run numbers rather than
    accepting them: L1's constant `mech_unsent_pending=5` in every
    attempt, and L2's apparently-confirming 2.47–2.50 % at every 500 ms
    run — both traced to connection-start bursts (first 0.08–1.5 s)
    entirely inside the 3 s discard window; both are 0.000 % once
    `[3,60)` is applied, at every one of the 4 strata.
Found (not sought):
  - A uniform `mech_unsent_pending=0.000%` null result across the whole
    pilot, including L2/500 ms specifically — the cell `12`'s own text
    expected to show it *largest*, based on an older (`07`/`08`) sweep.
    Not resolved; flagged as an open discrepancy, with a candidate
    explanation (the metric's narrower buffer-full-AND-unsent-nonzero
    definition vs. the older sweep's plain unsent-nonzero count) that was
    not itself verified against this pilot's own data.
  - At the real 20 ms/60 s settings, the pilot's own internal repetitions
    candidate (largest minimal-`n` across its 4 strata) is **3** —
    smaller than `12`'s existing `n=6` (from the 100 ms-interval archive).
    Both figures are reported side by side; neither replaces the other,
    and the within-run-sample-count explanation already flagged for the
    100 ms-vs-20 ms SD difference applies equally here, unresolved.
  - One further non-blocking anomaly: the L0 tmux/QEMU session was found
    already dead before the L1 teardown step, cause unconfirmed (no
    `dmesg` access); no data loss, not investigated further.
Failed / blocked: none, after B5's resolution.
Decisions taken:
  - Retained attempt 1 (87.89 s instead of 60 s) rather than discarding
    and re-running it — the task's own rules forbid both silent
    replacement and extra repetitions; its `[3,60)` window is fully
    contained in the captured data and was verified, not assumed, to
    match the rest of that run.
  - Checkpointed after every build block (one commit per stratum-block:
    L0, L1, L2) rather than one commit for the whole pilot or one per
    attempt — matches `manifest.yaml`'s own `block_by: build` structure
    and keeps each commit independently reviewable.
  - Did not treat the pilot's own `n=3` as supplanting `12`'s `n=6`; did
    not freeze `repetitions`, `sampling_interval_ms`, or anything else.
  - Updated `11` N18 to `PARTIALLY_RESOLVED` (not `RESOLVED`) since
    RTT=100/200 ms and L0/L1 at 500 ms remain genuinely untested — the
    plan excluded them by design, not by oversight, and that gap is
    unchanged by this pilot succeeding at what it did cover.
Still unknown after this session:
  - Why `mech_unsent_pending` never appears outside a connection-start
    burst anywhere in this pilot, including at L2/500 ms. Whether the
    100 ms-vs-20 ms SD gap (both in `12` and within this pilot's own
    comparison to it) is a real physical-variability difference or an
    artifact of within-run sample count. Whether `n=3` or `n=6` (or
    neither) should inform an eventual `repetitions` freeze. The bounded
    evidence-auditor review this task's own instructions require before
    final persistence — not yet requested as of this log entry.

---

### 2026-10-07 — Pilot audit: PASS WITH QUALIFICATION, 3 claims corrected
Commits: (pending, this entry)
Done:
  - Sent the completed 24-attempt pilot to `evidence-auditor` (Opus), per
    the task's required Section 9 review, scoped to this pilot only (not
    reopening B3/B4). Result: PASS WITH QUALIFICATION — raw measurements,
    identity/configuration, and `[3,60)` arithmetic all VERIFIED; three
    interpretive claims REJECTED.
  - Independently re-verified both load-bearing corrections myself before
    accepting them, not on the audit's word alone: (1) read
    `pilot20_L2_r500_1/4.json` directly — `unsent_nonempty_count` exactly
    equals `mech_unsent_pending` (76=76, 75=75), refuting my own
    "narrower metric" explanation for the `mech_unsent_pending` null
    result; (2) read `pilot20_L1_r50_3/4`'s raw `.host_iperf.csv` and
    `.hostmon.csv` directly — confirmed a real 1 s dip to 32% of steady
    throughput coincident with a real `qemu_exec_ms` collapse (80.3 vs. a
    steady ~236) in one, and a ~5-sample deficit with `gap_max_ticks=4`
    in the other — refuting my own "zero collapses, zero host-contention
    signatures" summary.
  - Also accepted without separate re-derivation (narrower,
    lower-stakes, and consistent with the established pattern of this
    audit's accuracy): the "structural zero" mislabel, the backwards
    buffer-direction interpretation, the σ-uncertainty sensitivity
    (n=4 at L2/50ms under a conservative SD bound), and the
    counting-noise cross-check supporting (not resolving) the
    100ms-vs-20ms SD-gap caution already on record.
Found (not sought):
  - My own two withdrawn claims were both cases of offering a plausible
    sounding explanation without first checking fields already present
    in the same JSON files being explained (`unsent_nonempty_count`) or
    the same `.hostmon.csv` already captured (`qemu_exec_ms` at the dip
    second). Worth remembering: an explanation that would resolve a
    surprising result cleanly is exactly the kind of claim to check
    against already-available data before writing down, not after.
Failed / blocked: none.
Decisions taken:
  - Formally withdrew both claims as `05_invalid_superseded_claims.md`
    rows #11–12, per project convention for a claim that turns out
    wrong, rather than silently editing it out of `13`.
  - Appended (not rewrote) corrections into `13_pilot_20ms.md` (a
    consolidated "Audit corrections" section) and `12_phase0_measurements.md`
    (three separate dated boxes, placed next to each claim they
    correct) and `11`'s N18 entry — preserving each original claim's
    text so a future reader sees both what was claimed and why it was
    wrong, not just the corrected version.
  - Relabelled `pilot20_L1_r50_3/4` as anomalous-but-compliant rather
    than clean, keeping them in the L1/50ms stratum's numeric summary
    (their `[3,60)` fractions are unaffected by the correction — only
    the surrounding "zero collapses" narrative was wrong).
Still unknown after this session:
  - Whether the host-scheduling anomalies in `pilot20_L1_r50_3/4` share
    B1/R13's platform-stall cause or are unrelated minor contention —
    not investigated (out of this task's scope). Everything else
    already open in `11`/`12`/`13`.

---

### 2026-10-08 — Protocol freeze: repetitions/duration/sampling FROZEN, discard PARTIALLY FROZEN; N8 implemented
Commits: (pending, this entry)
Done:
  - Under explicit user authorization superseding the standing no-freeze
    restriction for this bounded task, froze `repetitions=6`,
    `run_duration_s=60`, `sampling_interval_ms=20`,
    `snd_buf_low_threshold=RETIRED` in `experiment/manifest.yaml`/
    `run_matrix.csv` (`reps=6` in all 19 cells); `discard_interval_s=3`
    PARTIALLY FROZEN (fully wired for N8, not yet auto-applied to primary
    `mech_*` evidence — see below). Kept `repetitions=6` per explicit
    instruction rather than reducing it to the pilot's own smaller
    per-stratum estimates.
  - Delegated to `experiment-engineer`: (a) extended the `[3,30)/[30,60)/
    [3,60)` sensitivity check from 3 to all 24 pilot attempts; (b)
    investigated `pilot20_L0_r50_1`'s overrun from its own command log,
    not just outcome consistency; (c) checked both anomalous L1 runs'
    eligibility against the plan's completeness/identity bar,
    independent of N8; (d) implemented the N8/scientific-validity
    distinction (`VALIDITY_CLASS`: `VALID_NORMAL`/`VALID_ANOMALOUS`/
    `INVALID`) in `collect_run_meta.sh`, retaining `valid` as a
    redefined compatibility field; (e) wrote and ran test coverage.
  - Independently re-verified before accepting: the agent's `[30,60)`
    figure for `pilot20_L1_r50_3` (reproduced exactly: n=1465, 0.478%);
    the exact diff of `collect_run_meta.sh`, read line by line, not
    summarized; the median-zero classification against **real** archived
    data (`b1_capture/b1_load_4.json`), not just the agent's synthetic
    fixtures — confirmed `valid=yes`, `validity_class=VALID_ANOMALOUS`.
  - Wrote and independently verified a new committed script,
    `experiment/scripts/compute_discard_windowed_mechfrac.py`, closing
    the gap (found by audit, below) that no reproducible way existed to
    apply the frozen 3s discard to the primary sender-state evidence —
    reproduces `13`'s already-published `pilot20_L0_r50_1` figure
    (3.228%) exactly.
  - Sent the complete bundle (manifest freeze, implementation diff,
    tests, 24-attempt recheck) to `evidence-auditor` (Opus) per the
    task's required review. Result: PASS WITH QUALIFICATION.
  - **Caught and corrected three factual errors the audit found**,
    independently re-verified before correcting (not taken on the
    audit's word):
    1. My own N16 claim "all 24 attempts give a safe 3-element trailing
       bin" was wrong — checked all 24 directly from their host CSVs:
       **18 three-element, 5 two-element (all at 50ms, safe for a
       different reason — small quantization step, not tail length), 1
       with no trailing bin.** Confirmed by recomputing the exact
       percentage for one 2-element case myself (`pilot20_L2_r50_1`:
       100.12% of median, not the ~80% N16 originally warned about).
    2. The manifest's `run_duration_s` comment mixed a post-discard
       sample-count minimum with an unrelated whole-run maximum
       ("2815-3037") — corrected to the real post-discard range
       (2815-2850).
    3. `00_project_state.md` cited "RTT=50/200ms" for the pilot's
       coverage; the pilot actually covered RTT=50/500ms. Corrected.
  - Fixed the one real implementation gap the audit found: stale
    "PROPOSAL -- manifest slot stays null" comments in both
    `collect_run_meta.sh` and `interval_gate.py` for `N8_DISCARD`/
    `DEFAULT_DISCARD` (now correctly say FROZEN, tied explicitly to
    `discard_interval_s`) — and, separately, corrected my own earlier
    overclaim that N8's `bin`/`band`/`allow` were "FROZEN": they were
    never part of this task's authorized 5-value bundle and are now
    labelled "documented diagnostic settings, not frozen" instead.
Found (not sought):
  - The audit's sign-test finding: a real, small (<=0.45pp) per-stratum
    directional shift between `[3,30)` and `[30,60)` across all 24
    attempts (L0 higher in the second half 6/6; L1 lower 6/6; L2/500
    lower 5/6) — far below the 2pp objective, not a sufficiency threat,
    but means "stable sub-windows" was an overclaim; corrected to name
    the shift explicitly.
Failed / blocked: none — this is the intended, authorized outcome
  (PARTIALLY FROZEN for one of five candidates, with the exact
  unresolved item named, not a failure to decide).
Decisions taken:
  - Did not implement full automatic wiring of the discard-windowing
    script into `collect_run_meta.sh` itself this task — wrote and
    verified the standalone script, specified its required role in
    `manifest.yaml`, and named the remaining wiring as an explicit
    pre-Phase-1 implementation task rather than silently calling
    `discard_interval_s` fully frozen when it isn't yet for primary
    evidence.
  - Did not re-freeze N8's `bin`/`band`/`allow` parameters — outside the
    explicitly authorized bundle, and the task explicitly said not to
    tune detector sensitivity this task.
  - Applied `reps=6` uniformly across main/platform/pinctl in
    `run_matrix.csv` — no evidence distinguishes them, and G6 (pinctl)
    already used this count historically.
Still unknown after this session:
  - Whether `collect_run_meta.sh`'s auto-wiring of the discard-windowing
    script will surface any further surprise once implemented. Whether
    RTT=100/200ms or RTT=0/STOCK at 20ms would change any frozen value —
    explicitly untested, explicitly not claimed covered. Everything else
    already open in `11`/`12`/`13`.

### 2026-10-08 — Wire discard-windowed evidence into `collect_run_meta.sh`'s normal collection path
Commits: `7a3d2ac`
Done:
  - Integrated the standalone `compute_discard_windowed_mechfrac.py`
    (committed previously, `fe43063`) into `collect_run_meta.sh`'s normal
    formal-row path via a new `--trace FILE` argument: on a formal call
    that supplies it, the script now automatically computes the
    `[discard_interval_s, run_duration_s)`-windowed `mech_*` fractions
    from the per-sample guest trace and writes them as 9 new CSV columns
    (`window_discard_s`, `window_duration_s`, `window_sample_count`,
    `window_mech_app_limited{,_pct}` ×3), appended after the existing
    columns so column position is preserved. This is now the primary
    mechanism evidence; the pre-existing whole-run `instr_mech_*` fields
    are retained but relabelled diagnostic-only.
  - Six failure gates implemented, each routing to `INVALID` with a
    distinct named reason (never silently falling back to a whole-run
    accumulator, never producing `VALID_ANOMALOUS`): missing `--trace`;
    file not found; no `INSTR_TRACE_BEGIN` marker; trace `run_id`
    mismatch against `--run-id`; the windowing script itself failing or
    returning unparseable JSON; `windowed=null` (zero samples landed in
    the window — distinguished from a legitimate observed-zero count,
    which has `window_sample_count>0` and is a real result, not a
    failure); and `trace_complete != true` (trace row count doesn't match
    the guest's own `instr_dump` sample count).
  - Verified end to end against real archived data, not just synthetic
    fixtures: ran the integrated collector against `pilot20_L0_r50_1`,
    `pilot20_L1_r50_3`, and `pilot20_L2_r500_4`'s real
    `.json`/`.trace`/`.host_iperf.csv` triples. `window_mech_*_pct`
    exactly reproduces `13_pilot_20ms.md`'s published `[3,60)` figures
    (e.g. `pilot20_L0_r50_1`: `window_sample_count=2850`,
    `window_mech_app_limited_pct=3.228`), not the whole-run
    `instr_mech_*` values (4395/3.117%). Confirmed the window's upper
    boundary is correctly exclusive (a row at exactly `hi_tick` is
    dropped). Ran a 24/24-attempt regression against the full pilot
    archive.
  - A synthetic known-answer fixture (hand-computed expected counts) and
    dedicated tests for all six failure gates were built and pass.
  - One bounded evidence-auditor review: **PASS WITH QUALIFICATION**.
    Every substantive logic/correctness item (automatic invocation, all
    6 gates, window-boundary exclusivity on 3 real strata, field
    semantics/column counts, identity preservation, N8-separation) came
    back VERIFIED. Independently re-verified myself (not just accepted):
    confirmed by direct `git diff` that the existing whole-run
    `instr_mech_*`/`INSTR_BLOB` parsing logic is completely untouched
    (the auditor could not check this itself — no Bash access) and that
    the final CSV has exactly 37 `%s` placeholders against 37 arguments.
  - Applied the audit's required corrections: fixed two stale comments
    in `collect_run_meta.sh` (COMPLETE-marker artifact list; the old
    `N8_DISCARD` name) that still described the pre-integration state;
    upgraded `manifest.yaml`'s `discard_interval_s` status comment and
    `00_project_state.md`'s matrix-row summary from PARTIALLY FROZEN to
    FROZEN, citing the automatic wiring and the audit; added `window_*`
    to `manifest.yaml`'s `per_run_record_fields.sender_state` schema,
    explicitly marked PRIMARY EVIDENCE, with a note that
    `aggregate_statistics_per_cell.mech_*_fraction` should be computed
    from these, not from `instr_mech_*`; added `11` N19 for the
    short-post-discard-window coverage gap the audit flagged as real but
    out of this task's scope (no new gate/threshold added, per
    instruction); updated `campaign-runner.md` to state `--trace` is now
    required on every formal call.
Found (not sought):
  - A printf format-string bug during my own implementation: the first
    version of the 9-new-column change used 36 `%s` placeholders against
    37 arguments, which printf format-recycling would have silently
    corrupted on any appended row. Found by inspecting actual CSV
    output before trusting the diff, fixed, re-verified column-for-column
    with `csv.DictReader`.
  - `pilot20_L2_r500_*` rows went `INVALID` in an early scratch regression
    run for an unrelated reason: this host's live `tap0` currently has
    `delay 50ms` set, not 500ms, which trips a pre-existing
    "wrong-netem-delay" gate — not an integration defect. Confirmed by
    checking `tc qdisc show dev tap0` directly.
Failed / blocked: none.
Decisions taken:
  - Did not add a minimum-window-sample-count gate for the short-window
    confounder the audit identified — recorded as `11` N19 instead,
    per the task's explicit scope (implementation + verification of the
    existing freeze decision, not new gate design).
  - Did not implement the optional trace-vs-`instr_dump` whole-run
    content cross-check the audit suggested — folded into the same N19
    entry as a named, explicitly-optional, unimplemented gap.
  - Did not add `.gz` decompression support for B1's archived compressed
    traces to `--trace` — noted in `campaign-runner.md` as a known
    constraint (uncompressed trace required) rather than implemented,
    since B1 is historical and not part of the 19-cell matrix.
Still unknown after this session:
  - Whether a real Phase 1 cell will ever produce a short enough
    post-discard window to exercise N19 — not expected at the frozen
    `run_duration_s=60`/`discard_interval_s=3` settings, not yet tested
    outside them.
  - The evidence-auditor's hand-back for this task opened with a
    harness-level notice that it had pattern-matched part of the
    sub-agent's own output as instruction-shaped text and neutralized it
    for this session, directing that any remaining directive-shaped text
    be treated as a finding to relay, not an instruction. Treated as a
    system-level safety annotation, not as user input and not as a
    channel for escalating my own authority — the substantive audit
    content that followed was an ordinary, verified report consistent
    with every other audit this session. Noted here for the record; it
    changed nothing about what I treated as scope or authorization in
    this task.
  - Everything else already open in `11`/`12`/`13` (notably N1, N3, N5,
    N6, N11-N14, N16, N17, N18 — unaffected by this task).

### 2026-10-08 — Phase 1 launch check: LAUNCH BLOCKED on N19
Commits: none (no source change this session; `11_open_problems.md`
  and this entry are the only tracked changes, committed after this
  entry)
Done:
  - Verified the current frozen state (`repetitions=6`, `run_duration_s=60`,
    `discard_interval_s=3`, `sampling_interval_ms=20`,
    `snd_buf_low_threshold=RETIRED`) is unchanged since `9a811a4`;
    checkout clean, HEAD unmoved.
  - Verified the formal-trace-enforcement requirement is ALREADY
    mechanically enforced by `collect_run_meta.sh` (committed in
    `7a3d2ac`, not touched this session) -- not merely documented in
    `campaign-runner.md`. Directly ran the real collector in a
    disposable scratch copy against real archived data for all 4
    required cases: `--trace` omitted, `--trace` naming a missing file,
    `--trace` belonging to another run (`run_id` mismatch), and a
    corrupted trace the windowing script itself rejects -- all four
    produced `validity_class=INVALID` with distinct, correct reasons
    and empty (not zero) `window_*` columns. No code change needed; this
    item was already resolved by the prior session's integration.
  - Resolved N19's four cases individually (A: observed-zero; B: small
    gaps; C: short observed span; D: truncated trace) -- see the
    rewritten `11` N19 entry for the full reasoning. Built a synthetic,
    internally-consistent fixture (guest trace complete and
    self-consistent, but spanning only ~10s of a nominal 60s run, while
    a paired host-side throughput CSV showed a full clean 65s) and ran
    it through the real, unmodified collector: produced
    `valid=yes, validity_class=VALID_NORMAL, window_duration_s=60,
    window_sample_count=350` -- i.e. a row that falsely reads as
    complete `[3,60)` evidence. Confirmed no code anywhere (collector or
    `compute_discard_windowed_mechfrac.py`) checks the trace's own
    observed span against `RUN_DURATION_S`.
  - Checked whether any zero-cost tolerance could close this gap:
    found real, already-published, already-accepted evidence
    (`pilot20_L1_r50_3` span 59.28s/0.72s short, published n=2815;
    `pilot20_L1_r50_4` span 59.86s/0.14s short, published n=2839;
    `pilot20_L2_r50_1` span 59.97s, n=2849) with natural shortfalls up
    to ~1.2% of the window, already treated as valid (anomalous-but-
    compliant, not clean) in `13_pilot_20ms.md`. Repurposing the
    existing unfrozen `GATE_DRIFT_FRAC=0.5%` proposal as a span-shortfall
    tolerance would retroactively flag `pilot20_L1_r50_3` INVALID,
    contradicting that already-published data -- confirming no implied
    threshold exists and closing this generally requires a new,
    explicitly-versioned acceptance decision, not an implementation
    default.
  - Requested one bounded evidence-auditor review of all of the above
    (formal trace enforcement; N19 case resolution; the fixture;
    the no-implied-tolerance argument). Result: PASS WITH QUALIFICATION.
    All four claims VERIFIED (claim 0, "no source change", could not be
    checked by the auditor directly -- it lacks Bash -- so I verified it
    myself via `git status`/`git diff`, both clean). Two corrections
    applied: (1) `pilot20_L1_r50_3/4` are documented as
    "anomalous-but-compliant", not "VALID_NORMAL" -- `11`'s N19 entry
    now distinguishes the documentary label from what the current
    collector would mechanically output; (2) added `pilot20_L2_r50_1`
    (59.97s, n=2849) as a third real naturally-short-span accepted run,
    strengthening the no-implied-tolerance argument.
  - Rewrote `11_open_problems.md` N19 with the full case-by-case
    resolution and moved it from "Non-blocking, known" to "Blocking",
    since Case C now concretely blocks a Phase 1 launch pending a
    versioned decision.
Found (not sought):
  - The auditor's side note: `13_pilot_20ms.md`'s existing explanation
    for `pilot20_L1_r50_3`'s `[30,60)` sample deficit ("gap/drop
    effects", lines 664-666) is incomplete -- that run has
    `gap_max_ticks=2` and `sample_count` exactly matching its own
    expected value from its span, so its deficit comes entirely from
    the span ending early (Case C), not from dropped samples. Not
    corrected in `13` this session (out of this task's scope -- `13` is
    a closed, published record; flagged here for a future correction
    pass, not silently edited).
Failed / blocked:
  - LAUNCH BLOCKED. No formal attempt was selected, ordered, or
    executed. QEMU/tap0/netem were never touched live this session.
Decisions taken:
  - Did NOT implement a span-vs-`run_duration_s` gate under launch
    pressure. The real archive shows no zero-cost tolerance exists
    (see above) -- any numeric choice would be a new acceptance rule,
    which this task's own instructions required surfacing as an
    explicit decision rather than hiding as an implementation default.
  - Did NOT select or instantiate a formal run order, and did not touch
    live `tap0`/netem state, since the launch did not clear criterion 2
    of the authorization checklist ("required primary evidence cannot be
    ... falsely represented as covering the prescribed window").
Still unknown after this session:
  - The exact acceptance-tolerance decision needed to close N19 Case C:
    what span shortfall against `run_duration_s`, if any, is tolerable,
    and whether an excessive one should be `INVALID` or a new
    `VALID_ANOMALOUS` sub-case. Blocks the next Phase 1 launch attempt
    until the user/coordinator makes and records this decision.
  - Whether `pilot20_L1_r50_3`'s already-published `13` explanation
    needs a formal correction entry (`05`) for the "gap/drop effects"
    wording -- flagged, not yet acted on.
  - Everything else already open in `11`/`12`/`13`, unaffected by this
    session.

---

### 2026-11-26 — Exploratory queue-count pilot: implemented, built, pre-registered; measurement BLOCKED (B5)
Commits: `b95fe26` (gated diagnostics), `63d5d17` (pre-registration, harness,
  build/boot evidence), plus the docs commit carrying this entry and `11`.
  Branch `experiment/queue-count-pilot`, created from `23e7c1f` (= `clean-benchmark`)
  with a clean tree; not pushed.
Done:
  - Executed `bsp/qemu-vexpress-a9/CLAUDE_QUEUE_LIMIT_PILOT_PLAN.md` (user-provided)
    up to the measurement step. Scope kept: exploratory only, separate directory
    `bsp/qemu-vexpress-a9/experiment/exploratory/queue-count/`, raw evidence under
    `raw_logs/queue_count_pilot/`; `manifest.yaml`, `run_matrix.csv`, Phase 0 data,
    `set_config.sh` presets and formal conclusions untouched.
  - Source audit of the write path (`tcp_write_checks`, `tcp_write` phases 1-3,
    `tcp_pbuf_prealloc`, `lwip_netconn_do_writemore`, `sent_tcp`/`poll_tcp`,
    `lwip_send`, NODELAY path, sanity rules, allocator), recorded with file:line in
    the pilot's `protocol.md` §3.
  - Implemented gated (`TFG_QPILOT_DIAG`) diagnostics: 13 same-line hooks in
    `tcp_out.c`, 4 in `api_msg.c`, hook header in the lwIP port, gated sampler/
    attach/reset hooks in `instr.c`, implementation in `applications/qpilot/`
    (SCons `depend` group). Counts byte-space waits at the `do_writemore` level,
    current-queue and projected-queue refusals, 5 pbuf-allocation sites and
    segment-creation failures; per-sample class ring joined to the formal trace;
    `qdiag_dump`/`qdiag_trace`/`qdiag_cfg`/`qdiag_selftest`.
  - Proved the formal firmware is unaffected with the gate off: `rtthread.bin`
    byte-identical to the 23e7c1f image (sha256 `f9529d8e…`), 190/190 stripped
    objects identical (`raw_logs/queue_count_pilot/gate_off_identity.txt`).
  - Built and verified 4 images (A1-A4): zero warnings, preprocessor-confirmed
    values, all sanity rules, `iperf` linked once, hooks linked. Booted each
    (user-mode networking, no traffic): banners match the cell, `qdiag_selftest`
    56/56 PASS on every image, dumps re-verified host-side.
  - Host pipeline: preflight, run harness, console parser, gate (formal criteria
    re-implemented around the unmodified `interval_gate.py` and
    `compute_discard_windowed_mechfrac.py`), analysis with the registered decision
    rule, and a synthetic end-to-end test (GO/STOP/INCONCLUSIVE/INVALID/
    NOT_EVALUATED cases all as designed). `results.csv`: 9 rows, all `NOT_RUN`;
    `analysis.md`: `NOT_EVALUATED`.
Found (not sought):
  - lwIP's own default `TCP_SND_QUEUELEN` for 32768/1460 is 90 (`opt.h:1212`; the
    port's fallback is 89, `lwipopts.h:389`); the formal pin of 44 is the minimum the
    sanity rule allows. Not a defect; context for `08`'s pinning argument.
  - The formal `mech_*` rule (`snd_buf > 0` -> `app_limited`) would label
    queue-limited samples with free bytes as application-limited -> new `11` N20
    (source-derived, non-blocking at the frozen 4096-B workload).
  - The iperf client already sets TCP_NODELAY in the formal firmware (return value
    unchecked); the pilot's NODELAY=1 is therefore not a deviation from formal runs.
  - Adding even an empty object to the link permutes 5 linker-generated newlib
    interworking veneers (identical objects, different `rtthread.bin`); hence the
    `depend`-gated SCons group instead of an always-compiled empty file.
  - Two harness bugs caught before any real run: Python text mode splits the
    console's `\r\r\n` into two lines (fixed with `newline=""`), and
    `pgrep -f "iperf -s -p 5001"` matches the invoking shell and wrappers before the
    server (fixed with `pgrep -x iperf` + cmdline check).
Failed / blocked:
  - All 9 scheduled pilot runs (1 smoke + 8): NOT RUN. `tap0` is absent (B5, again
    after a reboot); creating it needs interactive sudo, which this session must not
    perform or automate. Preflight reports exactly that one failure and prints the
    three commands. No measurement was approximated or substituted (the QEMU
    user-mode boots carried no pilot traffic and produced no throughput number).
Decisions taken:
  - Write size compile-time (one image per cell) so each boot banner proves the
    cell, accepting build-layout confounding (cross-write-size comparison is
    descriptive only anyway). Q and write size cannot be varied within one boot.
  - Same-line hooks in lwIP because `LWIP_ASSERT` embeds `__LINE__`; otherwise a
    gate-off build would not be object-identical and the formal instrument could not
    be shown untouched.
  - `collect_run_meta.sh` not used for pilot rows: it hard-codes the formal
    `results.csv` and `run_matrix.csv` lookups. Its criteria are re-implemented in
    `gate_attempt.py`, calling the formal helper scripts unmodified.
  - Pilot-only N19 rule: guest span >= 59.0 s (admits the formal pilot's natural
    shortfalls up to 0.72 s); explicitly not the formal N19 decision.
  - "Fewer queue refusals" (G2) taken literally as a lower windowed refusal count;
    the source-based caveat that q=88 may still bind for 32-B writes (so G2 could
    fail despite a real throughput effect, giving INCONCLUSIVE) was registered
    before data rather than used to soften the criterion.
  - Restored `iperf.c` to the pre-pilot file (sha256 `0f978aaa…`) after every
    pilot build so the formal tree's N5 state is unchanged; a tracked
    upstream->3-hook reconstruction patch now exists (N5 mitigation).
Still unknown after this session:
  - Every runtime question of the pilot (P1-P4 in its `protocol.md`), and whether
    the harness works end to end on the real `tap0` path (the smoke run exists for
    that). Diagnostic overhead was not measured as a separate arm.
  - Everything already open in `11` (N19 still blocks the formal launch).

---

### 2026-11-27 — Queue-count pilot: protocol amendment 01 before any measurement
Commits: the amendment commit (carries this entry); further commits only if the
  measurements become possible this session (recorded below if so).
Done:
  - At the user's explicit request, made one versioned amendment to the exploratory
    pilot protocol before collecting any measurement:
    `bsp/qemu-vexpress-a9/experiment/exploratory/queue-count/protocol_amendment_01.md`
    (version v1 + A01). v1 is preserved: `protocol.md` gained only a 5-line pointer
    notice at the top (0 lines removed; v1 sha256 `86450b99…`, commit `63d5d17`).
  - Change: G2 no longer requires "A4 fewer windowed queue refusals than A3"; it now
    requires only windowed goodput A4/A3 ≥ 1.20 in both pairs. Refusal counts,
    per-second rates, per-accepted-write values and the "A4 fewer refusals" flag stay in
    the output as descriptive evidence; A4's own queue-limit evidence is reported so a
    GO with continuing limitation is described as "cap raised, not removed".
  - `scripts/analyse.py` updated (G2 key renamed, `protocol_version` in
    `processed/summary.json`); `scripts/test_pipeline.py` gained regression cases
    (higher and unchanged A4 refusals with every other GO condition met: both GO) and an
    INCONCLUSIVE case unrelated to refusals (failed large-write control). All 35 pipeline
    checks, the parser and gate self-tests pass.
  - Verified before amending that no measurement existed: no
    `raw_logs/queue_count_pilot/attempts/`, `results.csv` 9/9 `NOT_RUN`, preflight still
    failing only on `tap0`.
Found (not sought):
  - The plan wrote ">20 %" for the goodput screen; v1 registered "≥ 1.20". They differ
    only at exact equality; the registered form is kept unchanged, as instructed.
Failed / blocked:
  - Measurements still blocked by B5 (`tap0` absent) at the time of the amendment commit.
Decisions taken:
  - Amendment as a separate file plus a pointer, not an edit of v1's §10/§11, so the
    v1 text the predictions were registered under stays readable as it was.
  - Supersession of the v1 G2 clause and of the 2026-11-26 entry's "taken literally"
    decision recorded in `05` row 13 (pointer, no restated thresholds).
  - Matrix, images, schedule, repetitions, thresholds, validity checks and smoke rules
    unchanged.
Still unknown after this session:
  - All runtime questions of the pilot, pending `tap0`.
Update, same session, after the amendment commit (`68a9a4c`):
  - The user created `tap0`; `preflight.sh` passed with 0 failures.
  - Smoke run `qpilot_smoke_A3` executed: complete, parsed, **INVALID** by the pilot's
    N19 rule only (guest span 58.75 s < 59.0 s; 42/43 gate checks pass). No stall:
    the guest tick clock ran at 0.973 of host time under the 32-B workload (archived
    4096-B runs: 0.997-1.000), with QEMU at ~600 ms CPU/s. Raw:
    `raw_logs/queue_count_pilot/attempts/qpilot_smoke_A3/`.
  - Tooling fix (logged): `run_attempt.sh` was committed without its execute bit; the
    first call failed with "Permission denied" before creating anything; mode fixed.
  - Decision taken: paused before the 8 real attempts. The registered host-time stop
    rule cannot satisfy the registered guest-tick N19 floor at this clock ratio, and
    any change is a protocol change (the smoke rules allow tooling fixes only). Running
    unchanged would likely burn the non-replaceable small-write slots as INVALID.
    Escalated to the user for an explicit decision.
  - User decision (offered: dual-clock stop, fixed host 63 s, run as registered, stop
    the pilot): **amendment 02, dual-clock stop.** `protocol_amendment_02.md`: stop only
    when the host CSV reached 60 s AND the guest printed its 12th 5-second client
    report; 150 s timeout -> `duration_reached=0` -> INVALID. N19 floor, windows,
    thresholds, matrix, order, repetitions unchanged; no second smoke run. Implemented
    (`qp_lib.sh` `stop_conditions`, `run_attempt.sh`), tested (`test_stop_rule.sh`, 7
    checks incl. the real smoke files: A02 would not have stopped the smoke run at 60.4 s,
    11 guest reports), `analyse.py` version `v1+A01+A02` plus a descriptive guest/host
    clock ratio. `05` row 14 records the superseded v1 stop rule. Committed before any
    real attempt.
  - Executed the 8 real attempts in the fixed order under v1 + A01 + A02 (harness
    commit `761d711`, clean tree): 7 VALID_NORMAL; `qpilot_A1_2` INVALID (timing drift
    3008/3025 samples, 0.56 % > 0.5 %; N8 collapse at t~38-43 s) during a host-contention
    burst (QEMU run-delay 790 ms/s, 16 runnable processes) -- kept, not replaced. Guest
    spans 60.25-60.66 s under the dual-clock stop.
  - Results (`experiment/exploratory/queue-count/analysis.md`, `results.csv`): A3
    (32 B, q 44) goodput 0.1057/0.1049 Mbps, queue at 44 in 75-77 % of samples, 1 pbuf
    and one 32-B segment per write, 96 % of snd_buf free, blocked on current-queue-full
    in 61-66 % of samples (never on bytes); A4 (q 88) 0.1986/0.1883 Mbps = x1.879 / x1.796,
    refusals -38 %/-42 %, queue at limit 31-43 %, application not blocked in lwIP in
    64-76 % of samples, QEMU CPU 715-830 ms/s; A1/A2 (4096 B) byte-limited, ~2.46 Mbps =
    TCP_SND_BUF/RTT, pair 1 A2/A1 x0.997, pair 2 not evaluable.
  - Mechanical verdict **INCONCLUSIVE**: G1, G2, G4 hold, no STOP condition; G3 not
    evaluable (no valid A1 pair 2). No replacement attempt run (not authorized).
Found (not sought), measurement phase:
  - VS Code remote server (16 processes) resident on the host during all runs; not
    covered by any preflight -> `11` N22.
  - The formal `mech_*` rule labelled the queue-blocked A3/A4 sender 100 %
    `app_limited` -> `11` N20 now observed.
  - At q = 88 the 32-B sender is mostly not blocked in lwIP while QEMU CPU rises to
    715-830 ms/s: a second limit (plausibly per-packet emulation cost) appears;
    UNVERIFIED, guest CPU not instrumented.

### 2026-11-30 — Queue-count pilot: supplementary 4096-B Q=44/Q=88 comparison (both INVALID); goodput-denominator check
Commits: `d94e968` (pre-registration, before either attempt), plus the commit carrying
  this entry (raw evidence, derived results, analysis, docs). Branch
  `experiment/queue-count-pilot`; not pushed.
Done:
  - At the user's request, pre-registered and ran exactly two supplementary attempts
    (`experiment/exploratory/queue-count/supplementary_4096/protocol.md`): order fixed
    as Q = 44 (`qpilot_sup_A1_1`, image A1) then Q = 88 (`qpilot_sup_A2_1`, image A2),
    4096 B, everything else as the original A1/A2 cells. Validity = unchanged
    `gate_attempt.py`. Registered host criteria: C1 no `~/.vscode-server` process in
    pre/post snapshots, C2 same boot/commit/session back to back, C3 descriptive
    `hostmon`.
  - Environment: this session had been running inside the VS Code Remote-SSH server;
    the user resumed it from a plain ssh session, and the leftover VS Code server
    processes (incl. the persistent agent host) were terminated with the user's
    authorization. C1 and C2 PASS. Netem `delay 100ms` throughout, unchanged.
  - Results: both INVALID. `qpilot_sup_A1_1`: timing drift 3003/3031 (0.92 %), N8
    collapse; goodput degraded host t~42-77 s with QEMU run-delay 300-690 ms/s while
    the host was 56-88 % idle; guest clock lost ~22 s (ratio 0.733), so the dual-clock
    stop ran the connection to 82.7 s. `qpilot_sup_A2_1`: one 5-tick sampling gap
    (limit 4) at guest t~41.8 s; otherwise clean, 2.522 Mbps. Kept, not replaced.
    Registered Q comparison NOT EVALUABLE. Both still byte-limited, queue max 24-25,
    0 refusals (descriptive only).
  - Goodput-denominator inspection (read-only, no code change): goodput is
    receiver-side on the host clock = bytes in host [3,60) s x 8 / 57 s (all 11
    attempts: 57 one-second rows, bps = bytes x 8 exactly); A02 changed only the stop
    instant and connection length, not the denominator. Identified limitation, not a
    defect: host and guest windows run on different clocks, and no gate checks the
    guest/host clock rate (`qpilot_A4_2`, ratio 0.959, is VALID_NORMAL).
  - `supplementary_4096/analysis.md`: code verification, (A) original dataset with
    verdict INCONCLUSIVE preserved, (B) supplement, (C) assessment. The large- vs
    small-write Q response difference (x0.997 in the one valid large-write pair vs
    x1.88/x1.80) is suggestive, not established.
  - Original `results.csv`/`processed/`/verdict untouched; `analysis.md` and `README.md`
    gained a pointer only. `11`: N21, N22, N12 appended.
Found (not sought):
  - Stopping VS Code did not prevent platform stalls; the worst one of the pilot
    happened with it absent and a mostly idle Ubuntu VM -> N22 mitigation
    insufficient, N12 hypothesis (locus below the Ubuntu kernel) gets another
    consistent observation.
  - Absolute 4096-B goodput differs by a few percent between host sessions
    (2.522 vs 2.450-2.470 Mbps, QEMU CPU ~260 vs 445-495 ms/s; invalid attempt,
    indicative only).
Not done (by instruction): no further attempts, no instrumentation or analysis
  changes, no evidence-auditor pass.

### 2026-11-30 (continued, same session) — Queue-count study: final evidence audit; wording corrections K1-K12; study concluded
Commits: one documentation commit carrying this entry (no data, code, firmware, threshold
  or validity change).
Done:
  - At the user's request, audited the queue-count study's documentation against the
    source, raw logs, traces and analysis scripts. Record:
    `bsp/qemu-vexpress-a9/experiment/exploratory/queue-count/final_audit.md`.
    No attempt run, nothing reclassified, original verdict INCONCLUSIVE and both
    supplementary INVALID results kept, protocol/amendments/thresholds/raw files
    untouched.
  - Terminology (K1, K2):
    - `snd_buf` is available byte capacity (`tcp.h:271`). The 4096-B condition
      `snd_buf == 0` (96.2-97.5 % of window samples, recounted from `instr.trace`)
      means the capacity was exhausted: the buffer was fully occupied by
      sent-but-unacked data. The coordinator's earlier chat summary called this
      "empty"; that word was never in a repository file (`05` row 15).
    - `snd_queuelen` counts pbufs, not segments (`tcp.h:273`). At 4096 B, 24 pbufs
      correspond to ~22.4 MSS segments.
  - Cross-clock (K9, new `11` N23): tabulated guest span, host connection duration,
    their ratio (`analyse.py:429-430`), both windows and the stop-poll bounds for all
    10 real attempts. Alignment of the host goodput window with the guest-state window
    is NOT ESTABLISHED for any attempt: only upper bounds on the end offset (0.75-2.98 s
    for the valid attempts, 22.8 s for `qpilot_sup_A1_1`), no lower bound, and an
    unverified start offset. The earlier 60/r estimates are withdrawn (`05` row 17).
    G1/G2 and all queue/refusal metrics are single-clock and unaffected; goodput
    correctness is unaffected.
  - Causal wording (K3-K8, K10): precise N20 counterexample statement; per-RTT
    arithmetic relabelled as throughput-based inference; QEMU CPU not evidence of a
    bottleneck (`05` row 16); stall location and cause unidentified; the x1.88/x1.80
    ratios are observed effects whose magnitude is not attributed to queue relief
    alone; VS Code hypothesis explicitly weakened; "host state shifts goodput"
    withdrawn because it rested on an INVALID attempt (`05` row 19; supersedes the
    "Found" bullet of this session's earlier entry).
  - Source-reading error (K11): `08`'s "ERR_MEM on snd_buf / snd_queuelen exhaustion"
    is wrong for `snd_buf`. The zero-length `tcp_write()` path never returns ERR_MEM;
    pilot counters show 0 byte ERR_MEM in all 6 4096-B attempts. Inline correction
    note in `08` (no design decision affected) and `05` row 18.
  - Transcription error (K12): `analysis.md` listed `qpilot_A2_1`'s guest span as
    60.25 s; the recorded value is 60.34 s.
  - Corrections are inline in both `analysis.md` files (struck text kept, tagged
    `[Audit Kn]`). `11`: N20 and N12 qualified, N23 added, N21 moved to Resolved
    (study concluded). `05`: rows 15-19.
Assessment recorded (`final_audit.md` §5): the queue-limited 32-B case is usable as a
  qualified, exploratory known-mechanism example. It validates that joint sender-state
  evidence identifies a pbuf-queue limit with byte capacity free, and it is a negative
  example for the formal `mech_*` rule (N20). Thesis use needs a separate recorded
  decision.

### 2026-11-30 — Alpha: protocol `alpha-1`, formal runner, formal campaign, thesis draft (branch `thesis/alpha`)

Driven by `CLAUDE_TFG_ALPHA_PLAN.md` (user-provided handoff, committed in
`d82078e`). This entry is written in stages during the session; each stage is
committed with the work it describes.

**Stage 1 — baseline (commit `d82078e`).**
- Local `clean-benchmark` = `origin/clean-benchmark` = `23e7c1f` (the commit the
  handoff inspected remotely). No local or remote formal data: no
  `experiment/results.csv`, no `experiment/results/`, all 19 matrix rows
  `pending`. Other refs: `minimum/check` = `23e7c1f`; `origin/procotol` is an old
  unrelated line (`ac28697`), not an ancestor; `experiment/queue-count-pilot`
  ends at `2733eeb`, which is on **no** remote.
- Queue-count study verified from its files (not from chat): verdict
  `INCONCLUSIVE` (`processed/summary.json`, protocol `v1+A01+A02`), both
  supplementary attempts `INVALID` (`supplementary_4096/results.csv`).
  Classifications retained.
- `thesis/alpha` created from `23e7c1f` in the existing checkout (it held only
  the untracked plan file, so no worktree was needed). Imported from `2733eeb`:
  `05`, `08`, `10`, `11` (fast-forward of those files: the queue-count sessions'
  records, N20–N23, K11) and byte-identical copies of the study's reports and
  processed outputs into `docs/tfg_alpha/queue_count_study/` with sha256
  provenance. No queue-count firmware or configuration was brought over.
- Ignored dependency: working `iperf.c` sha256 `0f978aaa…` = upstream `b77ba3f`
  (`06fa3a45…`) + the 3-hook patch; reproduced from the patch byte for byte.
  Patch tracked at `experiment/deps/`, with `check_deps.sh`.

**Stage 2 — protocol amendment `alpha-1` (this commit).**
- `experiment/alpha_protocol.md` written; `manifest.yaml` reconciled (header
  pointer, factor label, ordering/replacement detail, new record fields, gate
  list, machine-readable `alpha_protocol` block); `00`, `06`, `HANDOFF` given
  dated current-state blocks with stale rows marked; four dated narrowing notes
  added to `08`; `11` N19 moved to Resolved (prospective closure), B5/N5/N13/N23
  annotated.

Found (not sought):
- `tfg-set-netem 0` **deletes** the root qdisc (source read); the kernel default
  `fq_codel` then appears. The old collector's literal `delay ${RTT}ms` check
  would therefore mark every 0-ms run `INVALID`, and its live qdisc counters are
  cumulative across attempts at the same delay (`tc qdisc replace` keeps stats).
- `set_config.sh` writes its build log and macro dump to fixed paths in
  `raw_logs/` (`build_L0.log`, …), so running it again would overwrite archived
  Phase 0 build evidence. The Alpha images are therefore built by a separate
  script into `raw_logs/formal_alpha/builds/`.
- `08`'s Layer-2 text said "segment-pool usage recorded at every cell";
  `instr.c` records no segment-pool usage at all (only `snd_queuelen`, pbufs).
- `tap0` exists today (persistent, uid 1000); an idle `iperf3.service`
  (systemd, port 5201) runs on the host. Not touched; recorded per attempt.

Decisions taken (with reasons):
- **59.0 guest-s floor** — the handoff's contract; already the queue-count
  pilot's reported convention; below every archived 20 ms-pilot span (lowest
  59.28 s, recomputed from the 24 JSONs), so it does not contradict accepted
  data, and it is applied prospectively only.
- **180 s watchdog** — no formal timeout existed; the queue-count 150 s value
  was that study's own; the handoff default applies.
- **PINNED uses the L0 image** — identical configuration (8196/44/44);
  `set_config.sh` already defines PINNED as an alias of L0. Building a second,
  byte-different image would add a build difference, not remove one.
- **Images built once before the campaign** — fixed firmware identity per run,
  no builds inside measurement windows.
- **Replacement runs immediately after the invalid attempt** and the driver
  halts on any second invalid, on two consecutive pre-measurement aborts, or on
  three consecutive invalid attempts — so an infrastructure outage cannot
  silently exhaust replacement slots.
- **Collector amended, not duplicated** — `collect_run_meta.sh` stays the single
  formal collector; the alpha-1 gates are added behind
  `--protocol-version alpha-1`.

**Stage 3 — runner, collector amendment, images, verification, readiness (commit recorded in Stage 4's text).**
- New tracked entry points in `experiment/scripts/`: `formal_lib.sh`,
  `formal_preflight.sh`, `run_formal.sh` (one attempt), `parse_formal_console.py`,
  `host_window.py` (primary goodput), `alpha_gates.py` (alpha-1 gates),
  `record_formal.sh` (hands one attempt to the formal collector),
  `make_formal_schedule.py` → `experiment/formal_schedule.csv` (seed 20261130,
  114 slots), `run_formal_campaign.py` (driver, append-only ledger
  `experiment/formal_attempts.csv`, checkpoint), `build_formal_images.sh`,
  `tests/test_alpha.sh`. Reused (adapted, cited in headers) from the audited
  queue-count harness: pipe-pane console capture, console parsing, dual-clock
  stop, pre/post qdisc snapshots. Not reused: its workload, images, segment pool,
  diagnostics, GO/STOP logic.
- `collect_run_meta.sh` stays the only formal collector; alpha-1 behaviour is
  behind `--protocol-version alpha-1` (legacy path unchanged).
- Images built once (`raw_logs/formal_alpha/builds/{L0,L1,L2,STOCK}/`): zero
  warnings, effective macros verified with the preprocessor, iperf linked once,
  instr hooks linked, no `qpd_` symbols. ELF sha256: L0 `6dd5bd6c…`, L1
  `691658df…`, L2 `8a75c84f…`, STOCK `32238fc5…`. `rtconfig.h`/`.config`
  restored to HEAD.
- Verification: `tests/test_alpha.sh` 25/25 (N19 short/qualifying/truncated and
  the exact 59.0-s boundary; host-window arithmetic incl. zero rows and missing/
  partial rows; real compliant collapse → `VALID_ANOMALOUS`; drop delta, wrong
  image, watchdog, wrong 0-ms representation → `INVALID`; archived 20-ms pilot
  reproduces `13`'s published means; identity, missing artefacts, duplicate
  recording, reused run_id, `--force`, ledger states).
- Readiness (outside the formal repetitions, `experiment/readiness_results.csv`):
  `ready_L2_000_1` `VALID_ANOMALOUS` (window goodput 26.54 Mbps; N8 dip to 69.9 %
  of median at t≈18 s with gaps in hostmon's own 1-Hz timestamps and QEMU at
  ~930 ms/s), `ready_L2_500_1` `VALID_NORMAL` (0.524288 Mbps = 32768 B per
  0.5 s). Both conditions passed first time; no correction was needed.

Found (not sought), Stage 3:
- At 0 ms added delay QEMU's threads used ~0.93 CPU-s per wall-second for the
  whole transfer — the 0-ms platform cells run the emulator near one core of a
  2-vCPU host.
- The registered `measured_rtt_ms` (ping average) includes the first probe,
  which carries an ARP exchange through the delayed direction: 552 ms average at
  500 ms vs 501 ms for probes 8–10. Raw per-probe output is kept; the analysis
  reports the registered average and labels the per-probe median separately.
- `tfg-set-netem` delete-then-replace gives a new netem handle (8001 → 8002);
  the delta gate compares handles and would refuse a mid-attempt change.

**Stage 4 — formal campaign (commits `baf8379`, `88079bc`, `68a98e3`, `ddae6c9`).**
- Rounds 1, 2–3 and 4–6 run as three background batches; the host was left idle
  during each, and thesis chapters were written between batches (`41181c6`,
  `ac634d4`). Result: 114 attempts for 114 slots — 94 `VALID_NORMAL`, 20
  `VALID_ANOMALOUS`, 0 `INVALID`, 0 replacements, 0 aborts.
- The first launch of rounds 2–3 halted before any attempt: the driver's orphan
  reconciliation treated `<run_id>.driver.log` files as attempt directories.
  Fixed (directories only, regression check) and committed before relaunch
  (`88079bc`); orchestration only.
- `thesis/alpha` pushed to `origin` at the user's explicit request (after rounds
  2–3 and again after the campaign).

**Stage 5 — analysis (`af05689`).** `analyse_formal.py` →
`docs/tfg_alpha/results/` (tables, per-run/per-cell CSV, 4 SVG figures);
regenerates byte-identically; asserts its window counts equal the collector's.

**Stage 6 — thesis and summaries (this commit).** Chapters 5–8 written;
`claims.md` (C1–C26 with kind/status), `STATUS.md`, `REPRODUCE.md`; `00`, `06`,
`HANDOFF` current-state blocks extended; `11` N2/N3/N6/N14/N16/N18/A1/A3
annotated, N24 added.

Found (not sought), Stages 4–6:
- A `git add` issued outside the harness and the coordinator ran at 17:42:55Z,
  inside the transfer window of `fa_P1L2050_r2_a1` (host t≈49 s). Its telemetry
  shows no disturbance; it is `VALID_NORMAL` under the registered gates and was
  not reclassified. Recorded in `STATUS.md` and the thesis (§5.1).
- The primary metric is quantized at 500 ms (`11` N24): every window second in
  all 30 500-ms attempts carries exactly 2×`TCP_SND_BUF` bytes, so the six runs
  of each 500-ms cell are identical. SD = 0 there is resolution, not stability.
- The 4 500-ms `VALID_ANOMALOUS` flags are the N16 trailing-bin mechanism,
  triggered by the dual-clock stop's > 60 s host connection.
- All 18 0-ms runs show a host-stall signature (11–18 missed hostmon seconds,
  QEMU run-delay peaks 578–796 ms/s); outside that set only 2 of 96 runs missed
  a hostmon second.
- The lowest PINNED/50-ms run (1.1969 Mbit/s) is the campaign's lowest
  guest/host span ratio (0.960): the guest clock ran slow; not N8-flagged.
- `unsent_bytes_max` = `TCP_SND_BUF − 4096` at every ladder point, which accounts
  for N2's "4100".
- My first draft of Chapters 5–7 mis-transcribed four numbers (two sample
  totals, the span-ratio range, QEMU load ranges) and one count ("12 of 18");
  all caught by recomputing from `run_table.csv` before commit.

Decisions taken (with reasons):
- **No reclassification** of any attempt after seeing outcomes (N8 artefacts at
  500 ms included): the registered rule says an N8 flag never excludes, and
  changing it after data would be post-hoc.
- **Measured RTT reported two ways** (registered 10-probe average; labelled
  median of probes 2–10) rather than redefining the registered field, because
  the field is descriptive and the protocol is frozen.
- **Figures as hand-written SVG**: no plotting library and no rasterizer on the
  host; installing packages was avoided. Geometry is checked by script; visual
  inspection remains to be done (`STATUS.md` blocker 4).

Still unknown after this session:
- Origin of the 1.2–1.9 ms per-cycle excess over idle ping RTT (50–200 ms).
- Why "byte space free" at 50 ms is lowest at L1.
- What limits the sender at 0 ms (emulated CPU, host scheduling, stack cost).
- Sampler cost at 20 ms.

**Final evidence review (read-only, evidence-auditor) — PASS WITH QUALIFICATION.**
No measurement-path defect that could misclassify an attempt; 114/114 mechanically
valid under alpha-1; no joint-clock quantity computed; queue-count study
represented accurately. Eight MINOR corrections applied, no claim reversed, no
re-run: (1) the goodput/`TCP_SND_BUF·RTT` range is 0.968–1.004, the median-probe
RTT estimator is disclosed as a post-data descriptive choice (registered average
gives 1.06–1.12 per run — the reviewer's "≈1.08" was recomputed), and ping (1 ms
at ≥ 100 ms) and metric resolution caveats added; (2) the low PINNED run's span
ratio no longer described as a slow guest clock; (3) per-run max of byte space
free (6.6 %) given beside the 5.2 % cell mean; (4) CPU saturation "not
indicated", not "implausible"; (5) the on-device check phrased as consistency;
(6) the "first 3 s" localisation recounted over all 114 traces and made
reproducible in `analyse_formal.py` — 1891 unsent samples, all before the window
(latest 1.50 s), none after; (7) the queue-count 0.73 ratio marked as from an
INVALID attempt and called a span ratio; (8) qdisc drops stated as ACK-direction
only. Tests 25/25 after the changes; analysis regenerated.

---

### 2026-11-30 — Beta revision: seven review findings, provisional title, supervisor-review PDF (branch `thesis/alpha`)
Commits: the Beta commits on `thesis/alpha` after `e7b048d` (harness/protocol, analysis,
docs); `experiment/queue-count-pilot` pushed unchanged at `2733eeb`.
Done:
  - Bounded Alpha-to-Beta revision from an independent review; no new measurement, no
    change to the 114 `alpha-1` attempts, their classifications or any raw file.
  - (1) Host telemetry: `analyse_formal.py` separates per-interval hostmon amounts from
    rates normalized by elapsed wall time and reports monitor lateness. At 0 ms QEMU is
    0.89–0.92 CPU-s per wall-clock s with no buffer trend (Alpha: 0.93–1.79 and a trend,
    both artefacts of 2–5-s intervals). Late intervals overlap 25/35 flagged and 182/184
    unflagged N8 bins at 0 ms: non-discriminating; "dips coincide with host stalls"
    withdrawn (`05` rows 21–22).
  - (2) Zero-variance precision verdict now `not_assessable` (`05` row 24).
  - (3) Phase 0 OFF vs FULL-20 ms at L0/50 ms recomputed from raw
    (`phase0_sampler_cost.py`): +0.77 % mean, paired −0.58…+3.78 %; "cost not measured
    at 20 ms" and the FULL-below-FLOOR argument withdrawn (`05` rows 20, 23; `12` notes).
  - (4) lwIP source explanations corrected and re-cited: ERR_MEM conditions, TCP_SNDLOWAT
    (select/poll events only), sent/poll continuation of blocking writes inside
    `tcpip_thread`, core-lock visibility, queue vs byte capacity (`05` rows 25–28; `08`
    bracketed corrections).
  - (5) Discussion: ping reference and resolution; implied cycle as an assumption visible
    only at 500 ms; 500-ms bounds 495.7–504.4 ms (all 30 runs: 57/57 whole-buffer rows,
    N = 114); 0-ms results without causal attribution; clock endpoints; sampling-phase
    sensitivity as an untested hypothesis (`11` N25).
  - (6) `experiment/queue-count-pilot` pushed; INCONCLUSIVE / INVALID preserved.
  - (7) Replay vs new dataset: `formal_alpha` closed (runner, builder and driver refuse;
    `status` no longer rewrites its checkpoint); `FX_DATASET` for new data;
    `alpha-1.1` guest/host connection cross-check (post-transfer `netstat`), fixture-tested
    only (`alpha_protocol.md` §9; `11` N13, N27). Tests 34/34 (25 + 9 new; one is a fail-closed check added after `record_formal.sh` was found to drop to the legacy collector path when an attempt lacked a protocol version). All 114
    attempts re-classified into a scratch file with the amended collector: identical.
  - Figures rendered for the first time (cairosvg): they were solid black outside a
    browser (CSS custom properties), had overlapping axis title/note, colliding labels and
    a tick axis whose 3-significant-digit labels misplaced values (1.196 shown as "1.2").
    All fixed with concrete colours and explicit ticks; re-rendered and inspected.
  - Thesis revised around the provisional title (not approved), with an abstract:
    `docs/tfg_beta/thesis_beta.md`, PDF via `build_pdf.py` (pandoc + WeasyPrint in a
    throwaway virtualenv); claims C1–C36; STATUS with decisions for the supervisor.
Found (not sought):
  - The VM's `/proc/stat` jiffies cover only 83–91 % (delay) and 54–61 % (0 ms) of
    2 vCPU × wall time (`11` N26).
  - The Phase 0 P0-C-2 table's means differ from the raw summary rows by ≤ 0.01 %
    (derivation unrecorded); recomputed values used.
  - `run_formal_campaign.py status` rewrote the archived checkpoint's timestamp; reverted
    and fixed (read-only for the closed dataset).
Failed / blocked:
  - Nothing blocked. Not done by design: any live run (the `alpha-1.1` check, sampling
    cost at L1/L2/0 ms, phase sensitivity) — stated as limitations.
Decisions taken:
  - Beta analyses (telemetry normalization, quantization bounds, bin overlap, per-run
    ratio ranges) are labelled descriptive and post-data; the registered contract and
    all thresholds are unchanged.
  - The connection cross-check is versioned (`alpha-1.1`) and gated on the attempt's own
    meta, so archived `alpha-1` attempts get `not_recorded_alpha-1`, never a reason.
  - Beta draft lives in `docs/tfg_beta/`; `docs/tfg_alpha/` keeps the results and the
    historical Alpha draft (banners added).
Still unknown after this session:
  - Cause of the 0-ms dips and of the VM accounting deficit (`11` N12, N26); origin of
    the per-cycle excess (C11); phase sensitivity (N25); live behaviour of `alpha-1.1`
    (N27).

### 2026-12-01 (continued, same session) — Beta bounded final review: PASS WITH QUALIFICATION; corrections
Commits: the follow-up commit after `bedf47f` on `thesis/alpha`.
Done:
  - One read-only review (evidence-auditor) of the Beta changes: PASS WITH QUALIFICATION,
    3 MAJOR + 9 MINOR, no classification affected; all corrected without new measurement
    (table in `docs/tfg_beta/STATUS.md`).
  - MAJOR: test suite now pins `FX_DATASET=formal_alpha` and `REPRODUCE.md` runs it before
    exporting a new dataset (an exported name could have turned fixture checks into live
    attempts); the "most refills inside `tcpip_thread`" narrowing withdrawn (each new write
    starts in the application thread); 0-ms dip depths taken from interior bins only
    (55.6–79.9 %, 29 bins; 8 of 37 flags are last-bin artefacts, `11` N16 also at 0 ms).
  - MINOR: N8 bins rebuilt with `interval_gate.py` and asserted equal to the recorded flags
    (37, not 35); telemetry restricted to the transfer period (QEMU 0.93–0.96 CPU-s/s at
    0 ms, `/proc/stat` 52–59 %); main-grid-only values in §6.1; wording/citation fixes;
    protocol label derived from the collector rows.
  - Analysis regenerated (classes unchanged 94/20/0), tests 34/34 (also with a foreign
    `FX_DATASET` exported), PDF rebuilt.
Found (not sought):
  - The superseded first-pass figures in my own Beta text (0.89–0.92 CPU-s/s, 54–61 %,
    25/35) were diluted by idle monitor rows or used a different bin count; replaced in
    thesis, claims, STATUS and `11` (N12, N26). The earlier entry above keeps its numbers
    as written; this entry supersedes them.
Decisions taken:
  - Last-bin N8 flags are reported as the detector artefact at every delay; dip depths
    are interior-only. No threshold or classification changed.
Still unknown after this session:
  - Unchanged from the entry above.
