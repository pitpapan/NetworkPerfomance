> **Superseded (2026-11-30):** this is the historical Alpha version. The current draft and its register, status and reproduction notes are in `docs/tfg_beta/` (`STATUS.md` first); corrections are listed in `docs/tfg_beta/claims.md` and `docs/tfg_evidence/05_invalid_superseded_claims.md` rows 20–31.

# Sender-side limits of bulk TCP in an embedded lwIP stack: an instrumented study on RT-Thread under controlled added delay

*Alpha draft, branch `thesis/alpha`. Working title: no supervisor-approved title or
institutional template exists in the repository, so none is assumed. Claim
statuses and evidence paths are in `docs/tfg_alpha/claims.md`; campaign coverage
in `docs/tfg_alpha/STATUS.md`.*

---

## 1. Introduction

### 1.1 Context

Small networked devices rarely run a general-purpose operating system. They run
a real-time operating system (RTOS) with a compact TCP/IP stack whose resources
are fixed when the firmware is compiled. lwIP is one of the most widely used of
these stacks. It was designed to provide a full TCP/IP implementation within a
few tens of kilobytes of code and very little RAM [Dunkels 2003]. RT-Thread is an
open-source RTOS that ships lwIP as its default stack and adds a socket
abstraction layer over it [RT-Thread].

In such a stack the memory a TCP connection may use for sending is a
compile-time constant. In lwIP it is `TCP_SND_BUF`, the number of bytes the
application may have handed to TCP that the peer has not yet acknowledged. A
second limit, `TCP_SND_QUEUELEN`, bounds the number of packet buffers (pbufs)
that may be queued. A third, `MEMP_NUM_TCP_SEG`, sizes the global pool of TCP
segment descriptors. All three must be chosen before deployment. Nothing at run
time reports which of them, if any, holds a transfer back.

TCP theory names the usual suspect. A sender cannot have more data in flight than
the smallest of its congestion window, the peer's advertised window and its own
send buffer. When one of these is fixed, throughput cannot exceed that window
divided by the round-trip time (RTT) [RFC 7323 §1; Semke et al. 1998]. With a
send buffer of a few kilobytes and an RTT of hundreds of milliseconds, that bound
is low. Knowing this formula, however, does not tell a developer what happens
inside a particular implementation on a particular platform. The formula does not
say whether the buffer is actually full, whether queued data is waiting to be
transmitted, or whether something else entirely (the application, the emulator,
the host) is the constraint.

### 1.2 Problem statement

Throughput alone cannot separate these explanations. A transfer whose rate is
close to `TCP_SND_BUF/RTT` is consistent with a full send buffer, but a matching
number is a correlation, not an observation of the buffer. This work therefore
looks inside the sender. It samples the joint state of the lwIP protocol control
block (PCB) — free send-buffer space (`snd_buf`), the queue of segments not yet
sent (`unsent`), the congestion window (`cwnd`), the peer's window (`snd_wnd`)
and the bytes in flight — periodically, during the transfer, without changing
the data path.

The registered research question of the project is:

> Under controlled RTT, which sender-side mechanism(s) limit bulk TCP throughput
> in this RT-Thread/lwIP configuration — send buffer under-occupied, occupied but
> unsent, or sent but released more slowly than the delay implies — judged from
> the sender's own joint PCB state rather than from throughput correlation?

The Alpha draft answers it within a working scope that is deliberately narrower
in causal ambition (protocol `alpha-1`, §1):

> In this RT-Thread/lwIP implementation under the specified virtualized testbed,
> how do configured send-buffer capacity and added path delay affect receiver
> goodput, what sender states are observed, and which explanations are supported
> or remain unresolved?

The difference matters. Observed sender states are measurements. The mechanism
behind them is an interpretation, and it may remain inconclusive even when the
measurements are sound. Chapter 6 keeps the two apart.

### 1.3 Objectives

- **O1 — Instrument.** Build and validate an in-transfer sampler of lwIP sender
  state on RT-Thread that reads the PCB from outside the data path, with a
  verifiable sampling schedule.
- **O2 — Protocol.** Define a reproducible, pre-registered measurement protocol
  with explicit validity gates, coverage rules and a bounded replacement policy,
  and implement it as a scripted harness.
- **O3 — Measurements.** Measure receiver goodput and sampled sender state over a
  grid of three send-buffer sizes (8196, 16384, 32768 bytes) and four added delays
  (50, 100, 200, 500 ms), six accepted repetitions per cell. Add a platform set
  with no added delay and a pinning control comparing the stock queue/segment
  configuration with the pinned one.
- **O4 — Interpretation.** State which explanations of the observed goodput the
  sender-state evidence supports, which it rejects and which it leaves open.
- **O5 — Limits.** Document what the virtualized testbed and the sampling
  instrument can and cannot establish.

### 1.4 Scope and exclusions

The study uses one stack (lwIP 2.0.3 in RT-Thread 5.3.0), one emulated board
(QEMU `vexpress-a9`), a TAP link to an Ubuntu host inside a VirtualBox virtual
machine, and one-sided constant delay added with Linux `netem`. The workload is
netutils-iperf, which writes 4096-byte blocks in a blocking loop. Real hardware,
other stacks, packet loss and congestion studies, write size as a factor and any
fitted throughput model are out of scope. `TCP_SND_QUEUELEN` and
`MEMP_NUM_TCP_SEG` are controls held at 44, not factors (§4.2).

A closed exploratory study that did vary the queue limit with a 32-byte workload
is reported separately in §5.6 as a counterexample relevant to interpretation. Its
attempts are not formal repetitions.

### 1.5 Practical value

The practical question for an embedded developer is how to size `TCP_SND_BUF` for
a link of a given delay, and how to tell, on the device, whether the buffer is
what limits a transfer. The instrument and protocol developed here answer the
second part for this platform. The measurements give the first part a concrete,
reproducible reference for one stack and one testbed. The study also documents
pitfalls that are easy to miss: a sampling trigger that silently produces no
samples, a configuration value that silently truncates to zero, and guest and
host clocks that disagree.

### 1.6 Structure

Chapter 2 introduces the TCP, lwIP and RT-Thread mechanisms needed later, and
related work on attributing TCP rate limits. Chapter 3 describes the instrument
and harness. Chapter 4 the experimental method. Chapter 5 reports the formal
results, separating them from pilot and exploratory evidence. Chapter 6 discusses
what the results support. Chapter 7 lists the limitations. Chapter 8 concludes and
gives reproduction instructions.

---

## 2. Background and related work

### 2.1 What limits a TCP sender

TCP numbers every byte it sends and the receiver acknowledges the highest
in-order byte received [RFC 9293]. At any instant the sender has some bytes
*in flight*: sent but not yet acknowledged. Three windows bound that amount:

- the **receive window** the peer advertises (`snd_wnd` in lwIP), so that the
  receiver is not overrun;
- the **congestion window** (`cwnd`), which the sender grows through slow start
  and congestion avoidance and shrinks on loss [RFC 5681];
- the sender's own **buffer**: data must stay buffered until acknowledged,
  because it may need to be retransmitted.

Without the window-scale option the receive window field is 16 bits wide, so
windows above 65535 bytes cannot be advertised [RFC 7323]. In a path with no
other bottleneck, one window of data is delivered per round trip. Throughput is
then bounded by `W/RTT`, where `W` is the smallest of the three limits. This is
the bandwidth-delay-product argument behind high-performance TCP extensions
[RFC 7323 §1] and behind automatic send-buffer tuning, which enlarges the buffer
until it stops being the bound [Semke et al. 1998].

It is a ceiling, not an identity. The sender reaches it only if the application
keeps the buffer supplied, the stack transmits promptly, and nothing else (CPU,
scheduling, emulation) is slower. This study is about telling these cases apart
from inside the sender.

### 2.2 lwIP's sending path

lwIP offers a raw callback API, a sequential *netconn* API and a BSD-like socket
API layered on it [Dunkels 2003]. A dedicated `tcpip_thread` runs the protocol
core. Application threads reach it by message passing or, when
`LWIP_TCPIP_CORE_LOCKING=1` (the case here), by taking a core lock and calling
into it directly (`01` F23).

The per-connection state lives in `struct tcp_pcb`. The fields used in this work
are (`lwip/tcp.h`, lwIP 2.0.3):

| Field | Meaning (source) | Unit |
|---|---|---|
| `snd_buf` | "Available buffer space for sending" — free capacity, not occupancy (`tcp.h:271`) | bytes, `u16_t` here |
| `snd_queuelen` | "Number of pbufs currently in the send buffer" (`tcp.h:273`) | pbufs |
| `unsent`, `unacked` | linked lists of segments queued but not sent, and sent but not acknowledged | segments |
| `cwnd` | congestion window; incremented by `mss` (`tcp_in.c`), so in bytes (`01` F09) | bytes |
| `snd_wnd` | peer's advertised window | bytes |
| `snd_nxt`, `lastack` | next sequence number to send; highest acknowledged | sequence numbers |

`snd_nxt − lastack` is the number of bytes in flight. `snd_buf` starts at
`TCP_SND_BUF` and falls as data is written. It rises again when ACKs release
acknowledged bytes. So `snd_buf == 0` means the configured byte capacity is fully
committed, to queued or in-flight data.

Three compile-time options size the sender:

- `TCP_SND_BUF` — the byte capacity above.
- `TCP_SND_QUEUELEN` — the maximum number of pbufs queued on the connection.
- `MEMP_NUM_TCP_SEG` — the size of the global pool of segment descriptors.

lwIP enforces the relations between them at compile time with `#error` checks:
`TCP_SND_QUEUELEN ≥ 2·TCP_SND_BUF/TCP_MSS` and
`MEMP_NUM_TCP_SEG ≥ TCP_SND_QUEUELEN` (`init.c`, `01` F32). In the RT-Thread port
`TCP_SND_QUEUELEN` is by default derived from `TCP_SND_BUF`. It had to be
decoupled to be held constant (`01` F03).

A blocking `send()` on a socket ends in `lwip_netconn_do_writemore()`. That
function clips each write to the free space reported by `tcp_sndbuf()` before
calling `tcp_write()`. When the free space is zero it calls `tcp_write()` with
length zero. This returns `ERR_OK`, and the write stays pending until a
`sent`/`poll` callback resumes it. `tcp_write()` returns `ERR_MEM` only when the
pbuf queue (or a projection of it) would exceed `TCP_SND_QUEUELEN` or an
allocation fails (`api_msg.c:1542-1553`, `tcp_out.c:316-336`; `08` K11). Waiting
for byte space and being refused by the queue limit are therefore different
events on different code paths. This difference becomes important in §5.6.

`TCP_SNDLOWAT` (half of `TCP_SND_BUF` in this port) only drives `select()`
writability notifications. Its references were traced exhaustively: the blocking
write path never consults it, so it is not a confound here (`08`, `01` F16).

### 2.3 RT-Thread

RT-Thread is a preemptive priority-based RTOS in which a lower number means a
higher priority (`01` F22). In this build:

- `tcpip_thread` runs at priority 10 and the iperf threads at 20 (`01` F20–F21);
- the software-timer thread runs at priority 4. Callbacks of timers created with
  `RT_TIMER_FLAG_SOFT_TIMER` run in this thread, not in interrupt context, so they
  may block on a mutex (`rtconfig.h:77-78`);
- RT-Thread mutexes implement priority inheritance;
- the system tick is 100 Hz, so timer periods are multiples of 10 ms.

Sockets reach lwIP through two layers. The POSIX file layer (DFS) maps a file
descriptor to a vnode. The socket abstraction layer (SAL), which lets
applications use one BSD socket API over different network stacks [RT-Thread],
maps that vnode to its own socket. Only then is lwIP's internal socket reached.
No public function returns the `tcp_pcb` of an application file descriptor. This
work adds a minimal accessor and walks all three levels (`01` F24–F26; §3.2).

### 2.4 Emulation and link shaping

QEMU emulates a target machine by dynamic binary translation [Bellard 2005]. The
`vexpress-a9` machine models an ARM Cortex-A9 board, but its timing is that of
the translated code on the host. It is not that of a real Cortex-A9. The guest
reaches the host through a TAP device. Linux `netem`, a queueing discipline,
adds configurable delay, loss and reordering to packets leaving an interface
[Hemminger 2005]. Here it adds a constant delay to the host's egress on the TAP
device, and nothing else. For a guest→host transfer that is the ACK direction,
so the added delay lengthens the RTT without delaying data packets. The receiver
is GNU iperf 2.1.9 on the host. The sender is the netutils-iperf client in the
guest, which speaks the iperf2 stream protocol.

### 2.5 Related work: attributing TCP rate limits

Diagnosing *why* a TCP connection runs at the rate it does is an established
problem. Approaches differ in their vantage point.

**Inside the sender's stack, by state accounting.** The TCP Extended Statistics
MIB [RFC 4898] has the stack itself accumulate the time a connection spends in
three sender states:

- *receiver-limited*: the advertised window is full;
- *congestion-limited*: the congestion window is full;
- *sender-limited*: transmission stopped for any other reason, such as the
  application or the send buffer.

This uses "TCP's ideal vantage point", because the stack knows why it stopped
sending each time it stops. Its cost is that the stack must be modified to
account for every transition.

**Outside the sender, by inference from traces.** T-RAT analyses packet-level
TCP dynamics in passive traces to infer the cause of each flow's rate. In the
traces studied, network congestion and receiver-window limits were the most
frequent causes [Zhang et al. 2002]. Inference from packets needs no access to the
endpoints but cannot see the sender's buffers.

**Buffer sizing.** Automatic socket-buffer tuning [Semke et al. 1998] is built on
the observation that a fixed send buffer, not the network, often bounds
throughput on long-delay paths. It grows the buffer with the congestion window.

This work sits between the first two approaches. It reads the sender's own state,
as the MIB does. But it does not modify the stack's data path. It samples the PCB
periodically from a separate thread, so it gets snapshots rather than complete
state-time accounting. Its three-way classification (§3.4) resembles the MIB's
states but is not the same: it is decided by free buffer space and the unsent
queue at the sampling instant, not by the event that stopped transmission. Section
6.4 explains why this matters. No new TCP mechanism is claimed. The `W/RTT` bound,
the 16-bit window and lwIP's queue checks are documented properties. The work
contributes the instrument, the protocol, and what they show on this platform.

---

## 3. Implementation

### 3.1 Measurement chain

```
 guest (QEMU vexpress-a9, RT-Thread 5.3.0)            host (Ubuntu VM, 2 vCPU)
 ┌───────────────────────────────────────┐            ┌──────────────────────────┐
 │ netutils-iperf client: send(4096 B)    │  data →    │ tap0 ──► GNU iperf 2.1.9 │
 │   │ blocking loop                       │──────────►│          server, -i 1 -y C│
 │ SAL / DFS sockets ─► lwIP 2.0.3 (PCB)   │            │                          │
 │   ▲ core lock                           │ ◄──────────│ netem delay on tap0 root │
 │ instr.c soft-timer sampler (20 ms)      │   ← ACKs   │ (host egress = ACK path) │
 │   └─ accumulators + 8192-slot trace     │            │ hostmon.py (1 Hz /proc)  │
 └───────────────────────────────────────┘            └──────────────────────────┘
        console (msh) ◄── tmux pipe-pane ──► run_formal.sh / collector
```

The guest sends; the host receives. Receiver goodput is measured on the host;
sender state is measured in the guest. The two sides are connected by the TAP
link and by the guest console, which the harness drives through `tmux`.

### 3.2 Reaching the connection's PCB

No public lwIP or RT-Thread function returns the `tcp_pcb` behind an application
socket (§2.3). The instrument resolves it in three steps (`01` F24–F26):

1. the application file descriptor → `fd_get()` → `dfs_file->vnode->data`, which
   holds the SAL socket index;
2. `sal_get_socket()` → `sal_socket->user_data`, which holds lwIP's own socket
   number;
3. a new eleven-line accessor, `lwip_get_tcp_pcb()` (`sockets.c:410`), which
   looks up lwIP's socket and returns `sock->conn->pcb.tcp` for TCP connections
   only.

The accessor is the only change to lwIP itself. It is read-only and is not called
on the data path.

The workload application is changed in three lines (`iperf.c`): an
`#include "instr.h"`, a call to `instr_attach_client_socket(sock)` immediately
after `connect()` succeeds, and a call to `instr_detach_client_socket(sock)` just
before `closesocket()`. `iperf.c` lives under the build system's ignored
`packages/` directory. The three lines are therefore kept as a tracked patch
against upstream commit `b77ba3f`, with a script that verifies the result byte
for byte (sha256 `0f978aaa…`, `experiment/deps/`). This closes a standing risk:
if the package is re-cloned and the hooks lost, the instrument still runs but
records zero samples.

### 3.3 The sampler

**Trigger.** The sampler is an RT-Thread software timer, created once at boot
with `RT_TIMER_FLAG_SOFT_TIMER | RT_TIMER_FLAG_PERIODIC` and started at attach.
Its callback runs in the timer thread (priority 4). The period is set from the
console (`instr_interval`). The firmware default is 100 ms; the formal protocol
sets 20 ms (2 ticks) at every boot and checks the firmware's read-back.

Two other triggers were tried and rejected. Their failure modes are instructive:

- **`tcp_poll`** fires when the PCB's poll counter reaches its interval. That
  counter is reset on every processed ACK (`tcp_in.c:1203`), so during a
  continuously acknowledged transfer the callback never fires. A 30-s live
  transfer produced zero samples (`01` F27–F28).
- **`tcp_sent`** fires inside ACK processing. Two consequences follow. Its rate is
  proportional to throughput, the quantity under study. And it always runs just
  after `snd_buf` has been replenished, so the emptiest-buffer moment of each
  cycle is never observed (`08`).

A periodic timer avoids both problems by design. Its firing does not depend on
packets, ACKs or lwIP's timers. The actual sampling instant still depends on the
timer thread being scheduled and on acquiring the lwIP core lock (§3.5).

**Lock discipline.** Each firing:

1. takes `LOCK_TCPIP_CORE()`;
2. validates the saved PCB pointer;
3. copies the needed fields into locals, including the walks of the `unsent` and
   `unacked` lists, which dereference the PCB;
4. releases the lock;
5. only then updates the accumulators and the trace.

No PCB memory is read outside the lock, and no accumulator arithmetic runs inside
it. RT-Thread mutexes use priority inheritance, so a lower-priority lock holder
is boosted rather than starved.

**Validation.** Between two firings the connection can close, and its PCB
memory can be reused from the pool for another connection. A pointer is
therefore accepted only if it is still in lwIP's `tcp_active_pcbs` list *and*
its local/remote port pair equals the pair recorded at attach. A failed
validation increments `stale_count` and records no sample. In every run so far
`stale_count` has been 0. The guard is unexercised, not shown to be unnecessary.

**What is recorded.** Per sample: `snd_buf`, `cwnd`, `snd_wnd`, `snd_queuelen`,
the bytes on the `unsent` list, and bytes in flight (`snd_nxt − lastack`), all
stamped with the guest tick. The sample goes to an 8192-slot ring (enough for a
60-s run at 20 ms) and to running accumulators: minima, maxima, means, counts per
state, `snd_queuelen` high-water, retransmission activity (`nrtx`), and the first
and last sample ticks. `instr_dump` prints the accumulators as one JSON line.
`RT_CONSOLEBUF_SIZE` is 256 bytes and longer `rt_kprintf` output is silently
truncated (`01` F29), so the line is assembled from several calls.
`instr_trace` prints the ring as CSV.

**Tiers.** A runtime switch selects `off` (the timer is not started at all),
`floor` (O(1) field copies) or `full` (adds the segment-list walks). The formal
protocol uses `full`.

### 3.4 Sender-state categories

Each sample is classified in this order (`instr.c`, sampler callback):

| Raw field | Rule | Label used in this thesis |
|---|---|---|
| `mech_app_limited` | `snd_buf > 0` | **byte space free** |
| `mech_unsent_pending` | `snd_buf == 0`, `unsent` non-empty | **bytes exhausted, unsent queued** |
| `mech_ack_pending` | `snd_buf == 0`, `unsent` empty | **bytes exhausted, all sent** |

The raw names are kept so that results can be traced to the firmware. They are
not used as claims. "App limited" overstates what the first test shows: free
byte space at one instant does not prove that the application failed to supply
data (§5.6, §6.4). The second and third categories exist only when the first
does not apply. They are therefore not counts of all samples with unsent or
unacknowledged data; those come from separate fields.

The formal analysis recomputes the categories from the trace, so that the first
3 s of each run can be excluded. In the trace the second test is "unsent bytes >
0", which can differ from "unsent list non-empty" only for a zero-length queued
segment. Each attempt compares the whole-run trace classification with the
firmware's own counters (`trace_vs_dump_mech_match`).

### 3.5 Self-checks and their limits

The sampler records its first and last tick and its sample count. For a fixed
interval of *k* ticks, a sampler that never missed a firing satisfies
`count = span/k + 1` exactly. Every attempt is checked against this. Missing
more than 0.5 % of samples, or any gap above twice the interval, makes the
attempt invalid. The check proves only that the sampler kept pace with the
*guest's own tick*. It does not show agreement with host time: the guest tick
ran at 0.73–1.00 of host time in the exploratory pilot (§7.3).

### 3.6 Cost of sampling

Phase 0 measured the cost of sampling directly (`12` P0-C-2). OFF, FLOOR and FULL
tiers were interleaved in one boot, 8 runs each, at 8196 B / 50 ms and a 100-ms
interval:

- OFF: mean 1 245 034 bit/s, CV 0.28 %.
- Medians of all three tiers agree within 0.4 %.
- FULL's all-runs mean is below FLOOR's, although FULL does strictly more work.
  This is evidence that the raw differences are noise rather than cost.
- Two runs contained short host-side throughput collapses. Excluding them
  brought all tiers within 0.3 %. That exclusion was a judgement made after
  seeing the data, and is reported as such.

No perturbation was detectable at that point. Cost was not measured at the
formal 20-ms interval, and this is a stated limitation (§7.2).

### 3.7 Harness and evidence

The formal harness (`experiment/scripts/`) runs one attempt per QEMU boot.
`run_formal.sh` does the following:

1. Preflight checks: tools, `tap0`, the netem wrapper, image hash, the `iperf.c`
   dependency, no other QEMU/iperf/build running, port free.
2. Applies the delay through the only permitted interface (`sudo -n
   tfg-set-netem`) and verifies its representation. For 0 ms there is no netem
   qdisc at all, and the kernel default `fq_codel` is root.
3. Boots the registered image, verifying its sha256, with the console captured
   from the first byte by `tmux pipe-pane`.
4. Pings the guest (10 probes), sets the 20-ms interval and the FULL tier, and
   resets the accumulators with the attempt's run_id.
5. Starts a dedicated iperf server for this attempt and identifies the QEMU and
   iperf processes from this attempt's own tmux panes (not by searching the
   process table), then starts `hostmon`.
6. Snapshots the qdisc counters and starts the client.
7. Stops the transfer when both clocks have reached 60 s, or at the 180-s
   watchdog (§4.4).
8. Snapshots the qdisc counters again, then collects two dumps and the trace and
   parses the console.

The attempt directory keeps every raw file: console log, boot banner, dumps,
trace, host CSV and stderr, qdisc snapshots, ping output, host process snapshot,
telemetry and metadata.

The single formal collector, `collect_run_meta.sh`, classifies each attempt. It
was extended for protocol `alpha-1` rather than duplicated. A driver walks the
fixed schedule, applies the replacement rules (§4.5) and appends one row per
attempt to an append-only ledger. Firmware images are built once, before
measurement, with their effective configuration verified through the compiler's
own preprocessor; their hashes are tracked, the ELF files are not. A test script
exercises the measurement risks named in the protocol: coverage, the host
window, classification, identity and resume (§4.6).

---

## 4. Experimental method

### 4.1 Factors and cells

| Set | `TCP_SND_BUF` (B) | Added delay (ms) | Cells | Accepted reps per cell |
|---|---|---|---|---|
| main | 8196 (L0), 16384 (L1), 32768 (L2) | 50, 100, 200, 500 | 12 | 6 |
| platform | L0, L1, L2 | 0 | 3 | 6 |
| pinning control | STOCK 8196/22/40, PINNED 8196/44/44 | 50, 500 | 4 | 6 |

The 19 cells and 114 accepted repetitions come from the matrix registered on
2026-10-08 (`run_matrix.csv`).

`TCP_SND_BUF` is the factor because it is the only sender-side capacity an
application developer sets. The ladder points have the following meaning:

- 8196 is the shipped value.
- 16384 doubles it.
- 32768 is the largest value tested. 65536 is not buildable as a working value,
  because `snd_buf` is a 16-bit field and 65536 truncates to 0 (`01` F33).
- In 4096-byte application writes the ladder is 2, 4 and 8 writes per buffer.

**Delay.** "Added delay" is the configured one-way netem delay on the host's
egress to the guest, which for this direction is the ACK path. The legacy column
name `rtt_ms` denotes this configured value, not a measured RTT. 0 ms means that
no netem qdisc is present at all.

**Controls.**

- `TCP_SND_QUEUELEN` and `MEMP_NUM_TCP_SEG` are held at 44 in the main and
  platform sets: the minimum that the compile-time rule requires for 32768
  (`2·(32768 div 1460) = 2·22 = 44`, `init.c`). This makes `TCP_SND_BUF` a
  single factor across the ladder.
- The pinning control asks whether that choice changes behaviour compared with
  the shipped 22/40, at two delays. It is an external-validity check, not a
  factor.
- `TCP_WND` (2048, the guest's receive window, irrelevant for sending), MSS 1460,
  no window scaling, the 4096-B blocking write loop with `TCP_NODELAY` as set by
  upstream iperf, and the 20-ms FULL-tier sampler are fixed.

### 4.2 Why the queue and segment limits are controls

lwIP rejects at compile time any configuration in which
`TCP_SND_QUEUELEN < 2·TCP_SND_BUF/MSS` or `MEMP_NUM_TCP_SEG < TCP_SND_QUEUELEN`.
So for full-size segments the queue limit is provisioned above what the byte
buffer can fill. Varying it upward is expected to show nothing, and that
expectation is derivable from the source (`08`).

What the formal runs add is the sampled `snd_queuelen` high-water in every cell.
It is reported as sampled evidence of headroom, not as proof that the queue limit
never refused a write between samples (§3.3, `alpha_protocol.md` §3).

### 4.3 Schedule

The schedule was generated once from the matrix with seed 20261130
(`formal_schedule.csv`) and fixed before measurement. It has six rounds. Round
*r* contains:

1. repetition *r* of every main and platform cell, grouped in one block per
   firmware image, with blocks in seeded random order and the five delays in
   seeded random order within a block;
2. the pinning-control round: a STOCK block and a PINNED block in seeded order,
   each with its two delays in seeded order.

Each attempt boots a fresh QEMU. PINNED uses the L0 image, which has the same
configuration. Images were built before the campaign. Every attempt verifies the
booted image's hash and records the protocol commit.

### 4.4 Windows, clocks and coverage

**Primary goodput (host clock).** Receiver bytes in host seconds `[3,60)` of the
attempt's single connection, multiplied by 8 and divided by 57 s. This requires
exactly the 57 per-second rows that start at 3, 4, …, 59 s. Seconds with zero
bytes, which iperf prints as short rows, count as zero. The trailing partial row
and the whole-connection summary are never used as interval rows. A missing or
misaligned row makes the metric unavailable and the attempt invalid. There is
no fallback to a whole-connection mean. Whole-connection figures are kept as
diagnostics.

**Sender state (guest clock).** The window is `[t0 + 3 s, t0 + 60 s)` in guest
ticks, where `t0` is the first sample. The 3-s discard covers the start-up
transient, which ended within 2 s at every point characterized in Phase 0, and
the connection-start burst, which ended by 1.5 s at the slowest pilot cell
(`13`).

**No alignment between the two.** The two windows have different origins (the
receiver's connection start and the sampler's first sample) and different
clocks. The guest tick is not shown to track host time (§7.3). Results are
therefore stated per clock. No quantity is computed that needs the two to be
aligned.

**Coverage contract (N19, `alpha-1`):**

- The guest span from first to last sample must be ≥ 59.0 guest-seconds,
  otherwise the attempt is invalid. The first and last retained sample are
  recorded separately, and passing the floor is not called complete coverage.
- The transfer is stopped only when the host CSV has a row ending at ≥ 60 s
  *and* the guest has printed its 12th five-second report, i.e. ≥ 60 guest-s.
- A 180-s host watchdog bounds each live transfer. If it fires, the attempt is
  invalid.

### 4.5 Validity classes and replacement

**Validity classes.** An attempt is `INVALID` if any registered gate fails. The
gates are:

- **identity:** wrong image, configuration, run_id or connection;
- **coverage:** N19, the host window, the stop rule, missing artefacts;
- **instrument:** zero samples, timing drift, gaps, bounds, stale PCB, an
  incomplete trace, failed read-backs or detach;
- **network path:** wrong netem representation before or after the transfer,
  or any qdisc drop or overlimit, counted as a delta between the attempt's own
  snapshots;
- **termination:** guest error lines or host iperf errors.

`VALID_ANOMALOUS` is a compliant attempt flagged by the N8 detector. N8 looks for
a 5-s bin of host goodput below 80 % of the run's median after the discard.
Anomalous attempts are kept and enter all aggregates. Everything else is
`VALID_NORMAL`.

**Replacement.**

- An `INVALID` attempt gets at most one replacement, under a new run_id, run
  immediately after it.
- A second `INVALID` attempt in the same slot exhausts the slot and halts the
  driver for a recorded decision.
- Failures before `iperf -c` (`ABORTED_PREMEASUREMENT`) produce no observation
  and are recorded but not counted.
- Three consecutive `INVALID` attempts also halt the driver.

No attempt is replaced for its outcome. No repetition is added.

### 4.6 Verification before measurement

The tests run before measurement (`tests/test_alpha.sh`, 25 checks) cover:

- **coverage:** a short but internally consistent trace fails N19, a qualifying
  trace passes, a truncated trace fails completeness, and 5900 ticks (59.00 s)
  passes while 5899 fails;
- **host window:** the window reproduces direct byte arithmetic including zero
  rows, and missing or partial rows cannot pass;
- **classification:** a real compliant collapse is `VALID_ANOMALOUS`, while drop
  deltas, a wrong image, a watchdog stop and a wrong 0-ms representation are
  `INVALID`;
- **archive stability:** archived pilot data reproduce their published figures;
- **identity and resume:** run_id mismatches, second connections, missing
  artefacts, duplicate recording, a reused run_id, `--force` and the
  replacement states behave as registered.

Two readiness runs outside the formal set, L2 at 0 ms and at 500 ms, exercised
the real path. Both passed first time, so no correction was needed.

### 4.7 Analysis

Runs are the unit of replication. Samples within a run are temporally
correlated and are not treated as independent.

Per cell the analysis reports:

- attempts and validity counts;
- each run's primary goodput;
- the mean, standard deviation (n−1), CV, minimum and maximum;
- per-run guest-window category fractions with counts and denominators, and
  their mean and SD across runs;
- window summaries of `snd_buf`, `snd_queuelen`, `cwnd`, `snd_wnd`, in-flight
  and unsent bytes;
- whether the nominal precision objective was met: a 95 % half-width
  `t·s/√n ≤ 2` percentage points per category per cell (`12`).

No hypothesis tests are run. The platform and pinning sets are reported
separately from the main grid.

## 5. Results

All numbers in this chapter are generated by `experiment/scripts/analyse_formal.py`
from committed evidence. Tables: `docs/tfg_alpha/results/results_tables.md`;
per-run values: `results/run_table.csv`; per-cell: `results/cell_summary.csv`.
Section 5.6 reports evidence from *outside* the formal campaign and is kept
separate.

### 5.1 Campaign execution and coverage

The 114 registered slots were filled by 114 attempts (2026-11-30, protocol
`alpha-1`). The protocol was committed at `e8dc15e`, the harness at `bcfd4ec`,
and the driver fix at `88079bc`. That fix corrected an orchestration defect that
stopped one launch before any attempt ran. The data commits are `baf8379`,
`68a98e3` and `ddae6c9`.

| Class | Attempts |
|---|---|
| `VALID_NORMAL` | 94 |
| `VALID_ANOMALOUS` | 20 |
| `INVALID` | 0 |
| `ABORTED_PREMEASUREMENT` | 0 |

No replacement was needed and no slot was exhausted. Every cell has six accepted
repetitions.

**Coverage.**

- Every accepted attempt has all 57 host rows of the `[3,60)` window. None of
  those seconds had zero bytes.
- Guest spans were 60.08–66.24 s, all above the 59.0-s floor. In every attempt
  the last window sample lies within one interval of the nominal window end.
- The window held 2849–2850 samples per run.
- qdisc drop and overlimit deltas were 0 in every attempt.
- The whole-run classification recomputed from the trace equalled the firmware's
  own counters in every attempt.

**Anomalous attempts.** The 20 `VALID_ANOMALOUS` attempts fall into two groups,
and both are retained:

- **4 attempts at 500 ms** (L0 once, L2 three times) are flagged only in the
  run's *last* 5-s bin. The worst bin is 76.0–78.0 % of the median. These are
  artefacts of the detector, as the raw rows of `fa_P1L2500_r1_a1` show:
  - The dual-clock stop lets the host connection run slightly past 60 s.
  - The last bin therefore contains a 0.3-s partial row.
  - That partial row pulls the bin's mean below the 80 % threshold, while every
    full second inside the window carries exactly 65536 bytes.

  This is the mechanism `11` N16 predicted; it is now observed in formal data.
- **16 attempts at 0 ms** (all 12 PC-L1/PC-L2 runs and 4 of the 6 PC-L0
  runs) contain interior dips to 46–78 % of the run median. Each coincides with
  host-level stalls. The host monitor itself missed 11–18 of its 1-Hz samples per
  run, and QEMU's run-delay peaked at 578–796 ms per second. The two unflagged
  0-ms runs show the same stall signature. Outside the platform set only 2 of 96
  runs missed a hostmon second, and run-delay never exceeded 174 ms/s. No
  main-grid or pinning attempt at 50–200 ms was flagged.

**Recorded deviation.** One `git add` issued outside the harness ran during
`fa_P1L2050_r2_a1`, at host t≈49 s. That attempt's telemetry shows no
disturbance: run-delay stayed at 37–86 ms/s and goodput at 4.6–5.0 Mbit/s per
second. It is `VALID_NORMAL` under the registered gates and was not reclassified.

### 5.2 Goodput in the main grid

Figure 1 (`results/figures/fig1_goodput_main.svg`) shows every run.

| `TCP_SND_BUF` | 50 ms | 100 ms | 200 ms | 500 ms |
|---|---|---|---|---|
| 8196 (L0) | 1.2356 ± 0.0036 | 0.6361 ± 0.0015 | 0.3233 ± 0.0002 | 0.131136 (all 6) |
| 16384 (L1) | 2.4676 ± 0.0146 | 1.2713 ± 0.0028 | 0.6461 ± 0.0009 | 0.262144 (all 6) |
| 32768 (L2) | 4.9083 ± 0.0220 | 2.5449 ± 0.0046 | 1.2924 ± 0.0006 | 0.524288 (all 6) |

*Mean ± SD (n − 1) of the six runs' host `[3,60)` goodput, in Mbit/s (10^6 bit/s).*

**Precision.** Run-to-run CV is 0.04–0.59 % in the main grid. At 500 ms all six
runs of a cell are identical. This does not mean there is no variation. The
sender delivers one whole buffer about every 0.5 s, so every run puts exactly
114 buffers into the 57-s window. The metric's resolution there is one buffer per
window (0.88 %), and the run-to-run variation is below that resolution.

**Buffer.** At each delay, doubling `TCP_SND_BUF` doubled goodput:

- L1/L0 = 1.997–1.999, against a buffer ratio of 16384/8196 = 1.999;
- L2/L1 = 1.989–2.002.

**Delay.** Goodput fell in inverse proportion to delay. Goodput divided by
`TCP_SND_BUF·8/RTT`, with the RTT measured by host ping before each run (median
of probes 2–10), is:

| Delay | goodput / (BUF/RTT) |
|---|---|
| 50 ms | 0.968 |
| 100 ms | 0.982–0.987 |
| 200 ms | 0.993–0.994 |
| 500 ms | 1.002–1.004 (within the metric's resolution) |

Across the main grid the ratio is therefore 0.968–1.004. Equivalently, the
implied cycle `TCP_SND_BUF·8/goodput` exceeds the idle ping RTT by 1.7 ms at
50 ms and by 1.2–1.9 ms at 100–200 ms. The excess is roughly the same for all
three buffer sizes. These comparisons use host-side quantities and the
configured constant only.

Two caveats on precision:

- **The RTT estimator was chosen after the data.** Using the median of probes
  2–10 is a descriptive choice made at analysis time; it is not part of the
  registered analysis (`alpha_protocol.md` §7). With the registered 10-probe
  average, which includes the ARP-carrying first probe, the same ratios are
  1.06–1.12 per run, i.e. above 1, which is why that average is not used as the
  reference.
- **Resolution at long delays.** ping prints three significant digits, so at
  100 ms and above each probe has a 1-ms resolution. At 200 ms one buffer per
  window corresponds to about 0.7 ms of cycle at L0. The 1.2–1.9 ms excess is
  therefore close to the resolution of both measurements at 200 ms, and it is
  unresolvable at 500 ms.

### 5.3 Sampled sender state in the main grid

Figure 2 (`results/figures/fig2_state_main.svg`) shows the "byte space free"
share per run.

| `TCP_SND_BUF` | 50 ms | 100 ms | 200 ms | 500 ms |
|---|---|---|---|---|
| L0 | 3.32 ± 0.33 | 1.73 ± 0.25 | 0.88 ± 0.06 | 0.38 ± 0.10 |
| L1 | 1.42 ± 0.35 | 0.98 ± 0.43 | 0.50 ± 0.23 | 0.25 ± 0.10 |
| L2 | 5.23 ± 0.76 | 1.80 ± 0.40 | 0.84 ± 0.29 | 0.44 ± 0.11 |

*"Byte space free", % of guest-window samples, mean ± SD over six runs. Each
run's window holds 2849–2850 samples.*

- **"Bytes exhausted, all sent"** makes up the rest: 94.8–99.7 % of samples.
- **"Bytes exhausted, unsent queued"** was observed in **0** of the 205 198
  main-grid window samples (and 0 of all 324 896 window samples). The firmware's
  whole-run counters do record unsent data (17–453 samples per cell, 1891 in
  total). All 1891 trace samples with unsent data lie before the window, the
  latest 1.50 s after the first sample, and none lie after it: this is the
  connection-start burst (`13`). "Zero" means none observed at 20-ms
  resolution, not proof of absence.
- **Precision objective** (95 % half-width ≤ 2 pp): met for "byte space free" and
  "bytes exhausted, all sent" in every cell. The largest half-width is 0.79 pp,
  at L2/50 ms. It is not established for "bytes exhausted, unsent queued", which
  had no variance to measure.
- **Pattern.** "Byte space free" falls with delay at every buffer size. At 50 ms
  it is not monotonic in buffer size: L1 is lowest. The 20-ms pilot showed the
  same ordering at 50 ms (`13`: 3.31 / 1.14 / 3.99 %).

Other window quantities (guest `[3,60)`, `results_tables.md`):

- **In flight.** Bytes in flight equalled `TCP_SND_BUF` in 94.8–99.7 % of
  samples, the same share as "bytes exhausted, all sent". This agreement is
  expected: with nothing unsent, bytes in flight equal the buffer's committed
  bytes. Because the two are computed from different fields (`snd_nxt − lastack`
  and `snd_buf`), the agreement is a consistency check on the instrument.
- **Congestion window.** `cwnd` was never below `TCP_SND_BUF` in any window
  sample. The lowest window value in the grid was 13 565 bytes, at L0/500 ms,
  against a buffer of 8196.
- **Peer window.** `snd_wnd` was 65535 in every window sample.
- **Queue length.** The sampled `snd_queuelen` maximum was 12–13 pbufs at L0/L1
  and 24–27 at L2 in the window, and 12–31 over the whole run, against a limit
  of 44.
- **Retransmission.** The retransmission activity indicator (`nrtx > 0`) was
  never observed.

### 5.4 Platform set (no added delay)

Figure 3 (`results/figures/fig3_platform_goodput.svg`).

| Quantity | L0 | L1 | L2 |
|---|---|---|---|
| goodput, Mbit/s (mean ± SD) | 31.98 ± 1.47 | 31.42 ± 1.67 | 29.70 ± 1.94 |
| byte space free, % | 94.87 | 95.96 | 96.43 |
| snd_buf ≥ 4096 B, % of samples | 81.8 | 95.9 | 96.4 |
| mean bytes in flight | 4415 | 4712 | 5349 |
| QEMU CPU time, ms per s (median) | 1453 | 1272 | 989 |

- **Goodput** did not increase with the buffer. The L2 mean is 7 % below L0's,
  about 1–1.5 run-to-run SDs, a difference six runs do not resolve.
- **Byte space free** dominated, and in most samples there was room for at
  least one whole 4096-byte write. Bytes in flight averaged 4.4–5.3 kB, i.e. 16–54 %
  of the buffer.
- **Emulator load.** QEMU's threads used 0.93–1.79 CPU-seconds per second
  (per-run medians) of a 2-vCPU host.
- **Host stalls.** All 18 runs show host stalls (§5.1), and 16 were flagged by
  N8. CV was 4.6–6.5 %, ten times the main grid's.

These cells characterize this virtualized testbed. They do not estimate what a
Cortex-A9 could do.

### 5.5 Pinning control

Figure 4 (`results/figures/fig4_pinning_050.svg`). STOCK (`TCP_SND_QUEUELEN` /
`MEMP_NUM_TCP_SEG` = 22/40) against PINNED (44/44), both with `TCP_SND_BUF` 8196:

| | STOCK 50 ms | PINNED 50 ms | STOCK 500 ms | PINNED 500 ms |
|---|---|---|---|---|
| goodput (Mbit/s) | 1.2353 ± 0.0035 | 1.2310 ± 0.0175 | 0.131136 (all) | 0.131136 (all) |
| byte space free (%) | 3.43 ± 0.25 | 3.66 ± 0.42 | 0.35 ± 0.04 | 0.32 ± 0.09 |
| `snd_queuelen` max, whole run | 12 | 12 | 12 | 12 |

- At 50 ms PINNED's mean is 0.34 % below STOCK's. One PINNED run, its sixth
  repetition (schedule order 112), reads 1.1969 Mbit/s. Without it the arms
  differ by less than their SDs. That run also has the campaign's lowest
  guest-span/host-duration ratio (0.960: a 63.3-s host connection for 60.75
  guest-s; the stop condition was met last on the guest side). The ratio is
  descriptive and is not a measurement of clock rate (§4.4), so it is not
  offered as the reason for the low value. The run passed every gate and N8 did
  not flag it.
- The main-grid L0/50 cell, which uses the same image as PINNED, gives
  1.2356 ± 0.0036.
- At 500 ms the arms are identical, at the metric's resolution.
- Under STOCK the sampled queue maximum (12 pbufs) stays well below its own
  limit of 22.

No equivalence test was designed. "No difference was observed at these two
points" is the extent of the claim.

### 5.6 Evidence from outside the formal campaign

**20-ms supplementary pilot** (`13_pilot_20ms.md`, 2026-10-07, 24 attempts,
earlier protocol with a host-clock stop). Its 50-ms "byte space free" means
(3.31 / 1.14 / 3.99 % for L0/L1/L2) and its L2/500-ms value (0.32 %) have the
same pattern and magnitude as the formal cells. The pilot is not pooled with
the formal data: its stop rule and acceptance criteria differ.

**Closed queue-count study** (exploratory, copied with provenance in
`docs/tfg_alpha/queue_count_study/`; source commit `2733eeb`). The study used a
modified firmware build with diagnostic hooks on lwIP's write path, a
`TCP_SND_BUF` of 32768 bytes and 100 ms of added delay. It compared 32-byte and
4096-byte writes at `TCP_SND_QUEUELEN` 44 and 88, with two attempts per cell.

- **Verdict:** `INCONCLUSIVE`, because its large-write control could not be
  evaluated. Its two supplementary attempts are `INVALID`. None of its attempts
  is a formal repetition.
- **What it observed directly, in its valid attempts:**
  - With 32-byte writes and Q = 44, lwIP refused writes because the pbuf queue
    was at its 44-pbuf limit, while ≥ 96 % of the byte buffer was free. 61–66 %
    of window samples had a write pending on such a refusal.
  - The formal three-way rule classified those same windows as 100 % "byte space
    free" (`11` N20, audit K3).
  - With 4096-byte writes the queue reached at most 24–25 pbufs and never refused
    a write. This is consistent with the formal L2 cells' sampled 24–31 pbufs.
- **Clock alignment:** the guest-span/host-duration ratio was 0.96–1.00 in the
  study's valid attempts (0.73 in one INVALID supplementary attempt), and the two
  windows' alignment was not established (`11` N23). This motivated the formal
  protocol's per-clock reporting.

---

## 6. Discussion

### 6.1 What limits the sender in the main grid

**Measured.** Across all twelve main cells:

- goodput scaled with `TCP_SND_BUF` (×2.00 per doubling);
- goodput was 96.8–100.4 % of `TCP_SND_BUF/RTT`, with RTT taken as the median
  ping probe (a post-data descriptive estimator, §5.2);
- in 95–99.7 % of samples the sender had no free byte space and nothing unsent;
- the congestion window and the peer's window were never sampled below the
  buffer.

**Supported interpretation.** In this grid the binding sender-side limit is the
configured send-buffer byte capacity, held by data in flight waiting for
acknowledgement. In the registered question's terms:

- the buffer is **not under-occupied**: "byte space free" has cell means of
  at most 5.2 % of samples (the per-run maximum is 6.6 %);
- it is **not occupied-but-unsent**: no window sample had unsent data;
- it is **occupied by sent data released at the acknowledgement pace**, the
  third category.

Two of the alternative limits are excluded by sampled state: the congestion
window and the receiver window. Two more are not indicated by the
measurements: retransmission (§6.2), and host or emulator saturation (QEMU at
53–443 ms per second as per-run medians, run-delay peaks up to 174 ms/s). Low
CPU time is weak evidence on its own (the same caution as audit K5), so the
latter is "not indicated", not excluded. This is the documented `W/RTT` window limit [RFC 7323 §1;
Semke et al. 1998] observed from inside the sender. It is a confirmation on this
platform, not a new mechanism.

**What remains open.** The registered question also asks whether data is
"released more slowly than the delay implies". The measured shortfall from
`W/RTT_ping` is 3.2 % at 50 ms and below 1 % at 200 ms. It corresponds to a
roughly constant 1.2–1.9 ms per cycle beyond the idle ping RTT. It is too small
to be resolved at 500 ms. The data do not show where these milliseconds arise.
Candidates include:

- guest processing of ACKs and refilling the buffer;
- the time the blocked writer takes to be rescheduled;
- emulation overhead;
- the host stack's ACK generation.

The guest-side "byte space free" share also falls with delay, from 3–5 % at
50 ms to under 0.5 % at 500 ms. That is the direction expected if refills after
each ACK take a roughly fixed time. But the host and guest windows are not
aligned (§4.4), so no decomposition is attempted. **Status: INCONCLUSIVE** for
the origin of the per-cycle excess; **SUPPORTED** for the main
send-buffer-limited reading.

The non-monotonic "byte space free" at 50 ms (L1 lowest), reproduced from the
pilot, is not explained either. One source-level detail is relevant:

- 8196 = 2 × 4096 + 4, so at L0 a 4-byte remainder of the buffer is filled by a
  clipped write;
- 16384 and 32768 are exact multiples of the write size.

That detail is not shown to cause the pattern. **Status: INCONCLUSIVE.**

### 6.2 Alternative explanations

| Candidate limit | Evidence | Status |
|---|---|---|
| Congestion window | `cwnd ≥ TCP_SND_BUF` in every window sample (lowest 13 565 B at L0/500 ms) | Not the binding limit in sampled state (sampled, 20 ms) |
| Peer receive window | `snd_wnd = 65535` throughout; ≥ every tested buffer | Not binding for buffers ≤ 32768 |
| Pbuf queue (`TCP_SND_QUEUELEN`) | sampled max 12–31 of 44; with 4096-B writes ≈ 24 pbufs held 32 KB in the queue-count study (exploratory observation) | Not observed at its cap; refusals between samples not excluded by sampling |
| Retransmission | `nrtx > 0` never observed; qdisc drop deltas 0 on the host→guest (ACK) direction only, which does not cover data segments | No activity observed; an activity indicator, not a count (`11` N10) |
| Application supply | "byte space free" cell means ≤ 5.2 % (per-run max 6.6 %) | The buffer is rarely left with free space, but free space is not evidence of application limitation (§6.4) |
| Host/emulator CPU | QEMU 53–443 ms/s (per-run medians) at 50–500 ms | Not indicated in the main grid; dominant candidate at 0 ms (§6.3) |

### 6.3 The platform regime (0 ms)

With no added delay the picture inverts:

- the buffer has free byte space in ~95 % of samples, usually enough for a whole
  write;
- goodput does not rise with the buffer;
- QEMU consumes 0.93–1.79 CPU-seconds per second;
- the host shows stalls.

**Rejected** for these cells: the send-buffer window as the limit. The buffer is
not exhausted, and more buffer does not help.

**Not identified:** what does limit the sender. Candidates are the emulated CPU,
which could slow the guest's protocol and application processing, host
scheduling (stalls were measured), or the stack's per-packet cost. CPU-time
figures alone are not evidence of a bottleneck (audit K5).

**Status: INCONCLUSIVE** for the mechanism; **SUPPORTED** that it is not the
configured send buffer. This is also the regime in which the raw field name
`mech_app_limited` would most mislead a reader: the instrument shows free buffer
space, not an idle application.

### 6.4 What the classification rule can and cannot say

The three-way rule decides on `snd_buf` first. It is therefore a statement about
byte capacity, not about who is waiting.

- The queue-count study supplies a direct counterexample: a sender blocked by
  the pbuf-queue limit with byte space free, which the rule labels "byte space
  free" (§5.6).
- RFC 4898's sender states [RFC 4898] are decided by why transmission stopped,
  and require the stack to account for every transition.
- This instrument trades that completeness for zero data-path changes. It sees
  snapshots at 20-ms intervals.

In the main grid the rule is informative, because almost every sample is in the
third category and the other limits are sampled well clear of the buffer. In the
0-ms regime and in the small-write case, its first category hides the cause.
A version that also records the write path's wait reason, as the exploratory
diagnostic did, would close this gap. That diagnostic was not part of the formal
protocol.

### 6.5 Practical reading

For this stack, at added delays of 50–500 ms, a bulk sender with 4096-byte writes
delivered one send buffer per round trip:

- goodput ≈ `TCP_SND_BUF·8/RTT`;
- 8196 bytes gave 1.24 Mbit/s at 50 ms and 0.13 Mbit/s at 500 ms.

Sizing therefore follows the bandwidth-delay product: `TCP_SND_BUF ≥ rate × RTT`,
subject to lwIP's own rules:

- `snd_buf` is 16-bit and the window is not scaled, so `TCP_SND_BUF` must stay
  ≤ 65535;
- `TCP_SND_QUEUELEN ≥ 2·⌊TCP_SND_BUF/MSS⌋`;
- `MEMP_NUM_TCP_SEG ≥ TCP_SND_QUEUELEN`.

The instrument offers a way to check, on a device, whether a transfer is
consistent with this regime. If "bytes exhausted, all sent" dominates and `cwnd`
and `snd_wnd` exceed the buffer in the samples, the observations are consistent
with the buffer being the binding limit. Short refusals or stalls between
samples are not excluded.

---

## 7. Limitations

### 7.1 Virtualized testbed

- **Emulated timing.** The guest is a QEMU-emulated board on a 2-vCPU VirtualBox
  VM. Its timing is that of translated code on this host.
- **Host stalls.** The host stalls intermittently. The stalls are visible as
  missed hostmon seconds and high QEMU run-delay, and their location (inside the
  VM or below it) is unidentified (`11` N12, N22).
- **0-ms cells.** These are dominated by the platform and are not hardware
  estimates.
- **Delay placement.** Delay is one-sided on the ACK path, so data packets are
  undelayed.

### 7.2 Instrument

- **Sampling.** The sampler is periodic at 20 ms. A sampled zero, or a sampled
  maximum below a limit, does not exclude short events between samples.
- **Sampling instants** depend on the timer thread being scheduled and on
  acquiring the core lock.
- **Sampling cost** was measured in Phase 0 at 100 ms, not at 20 ms.
- **PCB-recycling guard.** It has never fired, so it is unexercised.
- **Segment pool.** `MEMP_NUM_TCP_SEG` usage is not sampled at all.
- **Retransmission** is visible only as an activity indicator.

### 7.3 Clocks and windows

- **Two clocks.** Host goodput and guest state use different clocks and
  different origins.
- **Guest/host span ratio.** In the formal attempts the ratio of guest span to
  host connection length was 0.960–1.000 per run. In the exploratory study it
  was 0.96–1.00 in valid attempts and 0.73 in one INVALID attempt. The ratio is
  descriptive: it compares windows with different endpoints and is not a
  clock-rate measurement.
- **No alignment.** The dual-clock stop guarantees enough collection on both
  clocks, not alignment. No joint quantity is computed (`11` N23).
- **Primary metric resolution.** The primary metric counts whole seconds of host
  receive. At 500 ms its resolution is one buffer per window (0.88 %), so
  run-to-run differences there are not observable.
- **Measured RTT.** The registered `measured_rtt_ms` is a 10-probe ping average
  whose first probe carries an ARP exchange. It overstates the RTT at long delays
  by about 50 ms, so Chapter 5 uses the per-probe median as well, labelled.

### 7.4 Scope

- **Configuration.** Three buffer sizes, one write size (4096 B), one stack
  version, one testbed, no loss and no competing traffic.
- **Unseen regimes.** `cwnd` never bound the sender here, so the study says
  nothing about congestion-limited regimes.
- **32768.** It is the largest value tested, not the largest feasible.
- **Pinning control.** It covers two points and is not an equivalence test.
- **Queue-count evidence.** It is exploratory (n = 2 per cell, one diagnostic
  image per cell). Its raw evidence lives only at commit `2733eeb`, on a branch
  that has not been pushed.

### 7.5 Process

- **N8 artefact.** The N8 detector flags the 500-ms trailing bin as anomalous
  (§5.1). This is harmless here because flags never exclude data, but the
  detector is not reliable at 500 ms.
- **Host intrusion.** One host-side `git add` intruded on a transfer window
  (§5.1).

---

## 8. Conclusions

**O1 — Instrument.** A periodic soft-timer sampler reads lwIP's PCB from outside
the data path. It reaches the PCB through a three-level descriptor translation
and an eleven-line read-only accessor, and its sampling schedule is self-checking
(§3). It produced complete 20-ms traces in all 114 formal attempts:

- no stale-pointer events;
- no timing drift above 0.5 %;
- trace and firmware counters in agreement.

Two simpler triggers were shown unusable, for documented reasons.

**O2 — Protocol.** Protocol `alpha-1` was fixed before measurement. It defines:

- per-clock windows;
- a 59-s coverage floor;
- a dual-clock stop;
- named validity gates;
- a bounded replacement rule;
- a seeded schedule.

It was implemented as a tested harness (25 checks) and produced 114/114 accepted
repetitions without a single invalid attempt.

**O3 — Measurements.** Goodput and sampled state are reported for all 19 cells,
with every run shown and every anomaly retained (§5).

**O4 — Interpretation.**

- **Supported:** at 50–500 ms of added delay the configured send-buffer capacity
  is the binding sender-side limit. The buffer is full of in-flight data awaiting
  ACKs, and goodput is 96.8–100.4 % of `TCP_SND_BUF/RTT` (RTT = median ping
  probe, a post-data descriptive estimator).
- **Supported:** at 0 ms the send buffer is not the limit.
- **Inconclusive:** the origin of the ~1.2–1.9 ms per-cycle excess (near the
  measurement resolution at 200 ms), the
  non-monotonic byte-space share at 50 ms, and the 0-ms bottleneck.
- **Rejected or narrowed:**
  - "byte space free" read as application limitation;
  - sampled headroom read as proof that a limit never bound.

**O5 — Limits.** Chapter 7 states them. Above all, these are measurements of an
emulated system on a virtual machine.

### Reproduction (summary; details in `docs/tfg_alpha/REPRODUCE.md`)

1. `git checkout thesis/alpha`; run
   `bsp/qemu-vexpress-a9/experiment/deps/check_deps.sh --reconstruct` to restore
   the patched `iperf.c` (upstream `b77ba3f` + tracked patch).
2. Create `tap0` once per host boot with 192.168.10.1/24, owned by the user. Install
   the `tfg-set-netem` wrapper.
3. `experiment/scripts/build_formal_images.sh L0 L1 L2 STOCK`. Image hashes must
   match `raw_logs/formal_alpha/builds/*/sha256.txt` to reproduce exactly the same
   firmware; a different toolchain gives different hashes and needs new records.
4. `experiment/scripts/tests/test_alpha.sh` (25 checks).
5. `experiment/scripts/run_formal_campaign.py` (resumes from the ledger), with
   nothing else running on the host.
6. `experiment/scripts/analyse_formal.py` regenerates `docs/tfg_alpha/results/`.

---

## References

- [Bellard 2005] F. Bellard. "QEMU, a Fast and Portable Dynamic Translator."
  USENIX Annual Technical Conference, FREENIX Track, Anaheim, CA, April 2005.
  https://www.usenix.org/legacy/events/usenix05/tech/freenix/bellard.html
- [Dunkels 2003] A. Dunkels. "Full TCP/IP for 8-Bit Architectures." Proc. 1st Int.
  Conf. on Mobile Systems, Applications, and Services (MobiSys '03), San Francisco,
  May 2003. https://www.usenix.org/conference/mobisys2003/full-tcpip-8-bit-architectures
- [Hemminger 2005] S. Hemminger. "Network Emulation with NetEm." linux.conf.au,
  April 2005.
- [RFC 4898] M. Mathis, J. Heffner, R. Raghunarayan. "TCP Extended Statistics
  MIB." RFC 4898, May 2007. https://www.rfc-editor.org/rfc/rfc4898
- [RFC 5681] M. Allman, V. Paxson, E. Blanton. "TCP Congestion Control." RFC 5681,
  September 2009. https://www.rfc-editor.org/rfc/rfc5681
- [RFC 7323] D. Borman, B. Braden, V. Jacobson, R. Scheffenegger. "TCP Extensions
  for High Performance." RFC 7323, September 2014.
  https://www.rfc-editor.org/rfc/rfc7323
- [RFC 9293] W. Eddy (Ed.). "Transmission Control Protocol (TCP)." RFC 9293,
  August 2022. https://www.rfc-editor.org/rfc/rfc9293
- [RT-Thread] RT-Thread Development Team. RT-Thread RTOS, source and
  documentation. https://github.com/RT-Thread/rt-thread (version 5.3.0 used,
  `include/rtdef.h`).
- [Semke et al. 1998] J. Semke, J. Mahdavi, M. Mathis. "Automatic TCP Buffer
  Tuning." ACM SIGCOMM Computer Communication Review 28(4):315–323, 1998.
- [Zhang et al. 2002] Y. Zhang, L. Breslau, V. Paxson, S. Shenker. "On the
  Characteristics and Origins of Internet Flow Rates." Proc. ACM SIGCOMM 2002,
  pp. 309–322. https://doi.org/10.1145/633025.633055
- lwIP 2.0.3 source, as vendored in `components/net/lwip/lwip-2.0.3/`
  (all `file:line` citations refer to this tree).
- netutils `iperf.c`, upstream commit `b77ba3f80f7ab48f7ec22685d495daa7bbffeb44`
  plus `experiment/deps/netutils-iperf_upstream-b77ba3f_to_formal.patch`.
