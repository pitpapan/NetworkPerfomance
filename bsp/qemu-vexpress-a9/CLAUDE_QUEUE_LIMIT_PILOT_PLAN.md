Claude Code execution plan — lwIP queue-count exploratory pilot
Objective and boundaries
Execute a bounded exploratory study of whether application write size can make lwIP's pbuf queue-count limit bind before the byte send-buffer limit, and whether increasing TCP_SND_QUEUELEN removes that limitation. Treat it as a feasibility test, not an approved change to the TFG thesis question or formal Phase 1 protocol.

Repository: ~/NetworkPerfomance (locate the real checkout if this path differs). Start from clean-benchmark; reference HEAD was 23e7c1fb66f1a29ccde7e99e6267d08e6dc118f3. Inspect live HEAD and working-tree state before doing anything.

Work autonomously through source audit, implementation, build, and permitted measurements. Do not fabricate results or claim experiments ran unless raw records exist. If blocked by missing tap0, interactive sudo, missing QEMU/iperf dependencies, or an unsafe dirty working tree, stop at the blocker, preserve completed work, and report the exact manual action needed. Never bypass permissions or automate password input.
Non-negotiable scope
- Work on a new local branch, experiment/queue-count-pilot, only if the working tree is clean. Do not stash, reset, delete, force checkout, push, or change unrelated work.
- Do not change experiment/manifest.yaml, experiment/run_matrix.csv, existing Phase 0 data, or any formal Phase 1 conclusions/results. Keep pilot sources, scripts, logs, and notes in a clearly separate experiment/exploratory/queue-count/ area (raw logs may be stored under a correspondingly named new docs/tfg_evidence/raw_logs/ folder).
- Do not disable LWIP_DISABLE_TCP_SANITY_CHECKS or deliberately violate lwIP's configuration constraints. No loss injection, artificial rate cap, new platform, or large instrumentation framework.
- Do not extend beyond the 4 cells/2 attempts each without a separate decision. One extra smoke run is allowed; log any invalid attempts and do not overwrite a run ID.
- Distinguish source-established mechanisms, advance predictions, observed measurements, and unverified explanations. Do not claim a novel TCP mechanism from a known queue limit.
Step 1 — source audit and preflight
Read these exact project areas before editing: 
- bsp/qemu-vexpress-a9/experiment/scripts/set_config.sh, set_netem.sh, collect_run_meta.sh, experiment/manifest.yaml
- bsp/qemu-vexpress-a9/applications/instr.c, instr.h
- components/net/lwip/lwip-2.0.3/src/core/tcp_out.c: tcp_write_checks(), tcp_write(), queue projection, allocation failures
- components/net/lwip/lwip-2.0.3/src/api/api_msg.c: lwip_netconn_do_writemore(), sent_tcp(), poll_tcp()
- components/net/lwip/port/lwipopts.h and docs/tfg_evidence/07_reproduction_notes.md, 11_open_problems.md
- Actual installed packages/netutils-latest/iperf/iperf.c, if present. It is gitignored and has important existing instr_attach_client_socket / instr_detach_client_socket hooks; never silently replace or lose them.
Verify build tools, iperf 2.x receiver, QEMU, tap0 addressing, host egress netem, and the ability to collect a 60 s run. b1_capture_run.sh has a machine-specific /tmp/claude-* dependency: do not assume it is portable.

Important implementation detail: do not count only tcp_write() == ERR_MEM. For a blocking netconn write, lwip_netconn_do_writemore() may clip len to tcp_sndbuf(), including zero bytes, and remain in NETCONN_WRITE without tcp_write() reporting ERR_MEM. Inspect and account for this separately.
Step 2 — minimal, auditable diagnostic changes
Before the pilot, implement small compile-time-gated diagnostics sufficient to distinguish:
1. blocked write with no byte-buffer space (NETCONN_WRITE / zero available bytes);
2. tcp_write() rejection because the current queue is full;
3. tcp_write() rejection because the projected queue after this write exceeds the limit, although current queue occupancy is lower;
4. pbuf allocation failure and TCP segment-pool allocation failure, where distinguishable;
5. no pending write / unknown reason.
Use per-run counters for actual failure sites, with source-location labels; record sampled pending-write state and last refusal reason only when its lifetime is well defined. Clear or expire the last reason after successful progress; a stale last reason is not proof of a continuing bottleneck. Preserve the existing sampler and connection identity/locking guarantees. Avoid printing inside the TCP hot path. Record diagnostics with the same run ID, separately from the existing formal mech_* metrics. Add a synthetic/test-mode check that counters, reset, and output agree with the intended conditions; keep any new overhead measurable with the existing instrumentation-on/off comparison.

Make application write size switchable between 4096 B and 32 B, with identical network connection behavior otherwise. Enable TCP_NODELAY for all four pilot cells using the actual socket setsockopt() path; verify success. If editing the gitignored netutils iperf, retain a tracked, reproducible patch and verify the instrumentation hooks survive each build. Update the exploratory copy of INSTR_APP_WRITE_BYTES / metadata so no 4096-B threshold is incorrectly interpreted as a 32-B write. Avoid unrelated refactors.
Step 3 — fixed exploratory matrix
Fixed across all cells: RT-Thread sender -> Ubuntu receiver; QEMU vexpress-a9; lwIP 2.0.3; MSS 1460; TCP_SND_BUF=32768; MEMP_NUM_TCP_SEG=96; TCP_WND=2048; RTT target 100 ms via one-sided host tap0 egress netem; TCP_NODELAY=1; no loss/rate shaping; blocking sends; 20 ms sampling, 60 s run, discard the first 3 s.
Cell	Application write	TCP_SND_QUEUELEN	Repetitions
A1	4096 B	44	2
A2	4096 B	88	2
A3	32 B	44	2
A4	32 B	88	2


For this TCP_SND_BUF and MSS, both queue configurations satisfy the current lwIP sanity rule. Keeping the segment pool at 96 in all cells reduces one competing limit; it does not prove there are no other allocation failures.

Pre-register the directional predictions: A1 vs A2 should show little response if 4096-B writes are byte-buffer-limited; A3 should show queue pressure if small writes occupy many entries; A4 should show fewer queue refusals and possibly higher throughput if queue count caused the problem. These are hypotheses, not guaranteed outcomes. Do not assume each 32-B write maps to exactly one pbuf or predict exact throughput from 44×32/RTT without observed segmentation evidence.
Step 4 — build, run, and preserve raw evidence
For every distinct firmware image, archive compiler output, macro dump, arm-none-eabi-nm iperf-symbol count (must be exactly 1), boot configuration banner, actual write size and TCP_NODELAY setting. Check rtconfig.h and .config agree; do not repurpose the frozen set_config.sh presets for new cells without an exploratory wrapper.

Before each measurement, confirm that no other benchmark is running and record measured RTT, tc qdisc before/after counters, QEMU/host load, guest/host run ID and times. Use iperf -s -p 5001 -i 1 on Ubuntu, and the guest client; preserve host per-second throughput data, guest instr_dump, full trace, and refusal diagnostics. Ensure instrumentation attach/detach works. Follow existing validity criteria; additionally reject incomplete guest sample span (the repository's N19 issue). Do not silently omit short/abnormal/failed runs or retry until a favorable result appears.

If tap0 cannot be created without user-authorized privilege, do not attempt privilege escalation; stop and report required setup. This is a known blocker B5. If the sampling window cannot be validated, label the result exploratory/incomplete; never call it a valid formal result.
Step 5 — analysis and stop/go decision
Compare within each write size (A1→A2 and A3→A4): throughput and between-run variation; remaining snd_buf; snd_queuelen peak/distribution; inflight; cwnd, snd_wnd; pending-write sample proportion; actual count/projection refusal events vs byte-space waits; pbuf/segment allocation failures; host contention and dropped packets. Compare the two write sizes descriptively only: their packet rates, CPU costs and ACK patterns may differ.

GO for a separately proposed validation study only if: the 32-B/44 case has direct queue-limitation evidence while byte space remains available, the 32-B/88 case shows fewer such failures and a repeatable material throughput increase (exploratory screening threshold: >20% in both paired comparisons), the 4096-B control shows no comparable queue effect, and no measured competing cause explains the result. The threshold is a screening convention, not statistical proof.

STOP if: the count limit does not become active; the q change has no repeatable effect; the run is explained by CPU/network/platform saturation; or evidence is ambiguous. Keep the null result. Do not adjust parameters repeatedly to force a positive outcome or automatically launch 6-repetition validation.
Required outputs
Create in the exploratory directory:
1. protocol.md with commit, exact changes, definitions, advance predictions, and known limitations;
2. tracked source/patches and a reproducible build/run script with preflight checks (no passwords);
3. results.csv with one row per attempt (including invalid attempts) and raw-file paths;
4. analysis.md stating observations vs causal conclusions, with the GO/STOP/INCONCLUSIVE verdict and what could not be established;
5. README.md with exact reproduction commands and environment prerequisites.
At the end, summarize modified files, builds/run counts actually completed, validation failures, and next blockers. Do not claim the thesis has increased in novelty until the evidence supports a substantive result. Do not push to GitHub.