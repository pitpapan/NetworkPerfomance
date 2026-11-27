# Exploratory queue-count pilot — analysis

**Verdict: NOT_EVALUATED.** Protocol version **v1 + A01** (`protocol_amendment_01.md`,
made before any measurement). No pilot attempt has been executed. Measurement is blocked
at preflight by open problem **B5**: `tap0` does not exist on the host and can only be
created with interactive sudo, which the pilot never performs or automates
(`scripts/preflight.sh`: 1 failure, "tap0 does not exist"). `results.csv` lists all 9
scheduled attempts as `NOT_RUN`. Nothing below is a measurement of the question in
`protocol.md` §2.

Labels: SOURCE / PREDICTION / OBSERVED / UNVERIFIED as defined in `protocol.md` §2.

## What was established (OBSERVED, build and firmware level only)

1. **The diagnostics do not change the formal firmware.** With all pilot source changes
   present and `TFG_QPILOT_DIAG` undefined, the formal L2 image is byte-identical to the
   image built from the base commit (`rtthread.bin` sha256 `f9529d8e…`; 190/190 stripped
   objects identical). After the four pilot builds and a formal rebuild, only the two
   objects that embed `__DATE__`/`__TIME__` differ, and only in those strings.
   Evidence: `docs/tfg_evidence/raw_logs/queue_count_pilot/gate_off_identity.txt`.
2. **The four images are the intended cells.** Each was built with zero warnings; the
   compiler's own preprocessor confirms `TCP_SND_BUF=32768`, `MEMP_NUM_TCP_SEG=96`,
   `TCP_WND=2048`, `TCP_MSS=1460`, the cell's `TCP_SND_QUEUELEN` (44/88) and write size
   (4096/32, also as `INSTR_APP_WRITE_BYTES`), `LWIP_TCPIP_CORE_LOCKING=1`,
   `LWIP_NETIF_TX_SINGLE_PBUF=0`; every lwIP sanity rule holds; `iperf` is linked
   exactly once; all 13 lwIP hooks, 4 sampler hooks and the NODELAY report are linked.
   Evidence: `raw_logs/queue_count_pilot/builds/<A1..A4>/`.
3. **Each image boots and reports its cell, and its diagnostic counters, reset and dump
   output agree with a scripted synthetic sequence.** `INSTR_CFG` and `QPILOT_CFG`
   banners match the cell; `qdiag_selftest` passed 56/56 on every image and its printed
   dumps were re-verified host-side (`BOOTCHECK_RESULT PASS`, 4/4). These boots used QEMU
   user-mode networking and carried no pilot traffic. Evidence:
   `raw_logs/queue_count_pilot/boot_checks/` (the earliest A3 log,
   `A3_user_20261126T234412Z`, was captured before the host parser existed; its
   `.check.txt` was produced afterwards with the same parser and also passes).
4. **The host pipeline classifies crafted cases as designed.** `scripts/test_pipeline.py`
   (synthetic fixtures in a temp directory, not measurements) reproduces GO (including,
   since amendment 01, A4 faster in both pairs with unchanged or higher queue refusals),
   both STOP paths tested (S1, S2), INCONCLUSIVE (failed large-write control; missing
   valid pairs), INVALID by N19 span and by qdisc drop, and NOT_EVALUATED.

## What could not be established

Everything about runtime behaviour: whether the queue-count limit becomes active for
32-B writes (P2), whether q = 88 changes throughput or refusal counts (P3/P3′), the
4096-B control (P1), the write→pbuf mapping and on-wire segment size, ACK behaviour of
the Linux receiver, allocation failures (P4), host contention during runs, and the
smoke run's check of the end-to-end harness on the real `tap0` path. The run harness
(`run_attempt.sh`) has been syntax-checked and its host-side pieces tested, but it has
never driven a real transfer.

## Source-level observations relevant to interpretation (SOURCE, not results)

- A byte-space wait in the blocking netconn path never appears as `tcp_write()`
  `ERR_MEM` (zero-length `tcp_write()` returns `ERR_OK`); counting only `ERR_MEM` would
  miss it. The diagnostics count it separately.
- The formal `mech_*` classification puts every sample with `snd_buf > 0` into
  `app_limited`; under a queue-count limitation with free bytes, those samples would be
  labelled `app_limited` although the application is blocked in lwIP. This only matters
  if the write size of the formal workload ever changes.
- The source predicts (P3′) that q = 88 would still bind for 32-B writes. Under v1 that
  would have forced INCONCLUSIVE even with a repeatable goodput effect; amendment 01
  removed "fewer refusals at q = 88" as a GO condition for that reason (and because
  refusal counts scale with the retry/ACK rate). Refusals are reported descriptively,
  and a GO with continuing queue limitation at q = 88 must be reported as "cap raised,
  not removed".

## Next step

The user creates `tap0` once (commands in `README.md` → Prerequisites), then the
schedule runs unchanged: `preflight.sh`, the smoke run, then the eight attempts in
`schedule.csv` order, then `analyse.py`. No parameter, threshold or order may change in
between.
