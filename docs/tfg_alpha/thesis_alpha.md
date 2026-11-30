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

*(Written from the formal campaign analysis.)*

## 6. Discussion

## 7. Limitations

## 8. Conclusions and reproduction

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
