# Instrumented Analysis of TCP Sender-Side Resource Limits in RT-Thread/lwIP under Controlled Network Delay

*Beta draft for supervisor review, branch `thesis/alpha`. **Provisional title**: it was
proposed for this revision and has not been approved by a supervisor; no institutional
template exists in the repository, so none is assumed. Claim statuses and evidence paths:
`docs/tfg_beta/claims.md`. Coverage, open decisions and the revision record:
`docs/tfg_beta/STATUS.md`. The Alpha draft (`docs/tfg_alpha/thesis_alpha.md`) is kept as
the historical record of the previous version.*

---

## Abstract

This thesis examines, inside one embedded TCP/IP implementation, when the sender's own
resources limit a bulk transfer. The system is lwIP 2.0.3 in RT-Thread 5.3.0 on an
emulated ARM Cortex-A9 board (QEMU), sending to a Linux receiver over a TAP link whose
acknowledgement direction carries a configured `netem` delay. A periodic sampler was added
that reads the sender's TCP control block every 20 ms — free send-buffer bytes, queued and
in-flight bytes, the congestion and peer windows — without changing the data path. A
scripted protocol with pre-registered validity gates then collected 114 accepted 60-second
transfers: three send-buffer sizes (8196, 16384 and 32768 bytes) at four added delays
(50–500 ms), a set without added delay, and a control for the pbuf-queue and segment-pool
limits.

With added delay, receiver goodput doubled with each doubling of the buffer and reached
95.5–99.6 % of one buffer per idle-ping round trip at 50–200 ms; at 500 ms the metric's
whole-buffer quantization cannot resolve the comparison. In 94.8–99.7 % of samples the
buffer had no free byte space and nothing waiting to be sent, and the congestion and peer
windows were sampled above the buffer. These observations support reading the configured
send-buffer capacity as the binding sender-side limit in that regime: a documented
window-per-round-trip property, observed here from inside the implementation. Without
added delay the buffer was mostly free and a larger buffer did not raise goodput; what
limits the sender there is not identified.

The work also documents what this kind of instrument cannot establish. A sampled zero is
not proof of absence; free byte space is not proof that the application limited the
transfer; the guest and host clocks are not aligned; and host telemetry inside a virtual
machine does not identify the cause of throughput dips. The contribution is an
implementation-specific analysis with its limits of inference stated. It is not a new
TCP theory or a validated, general bottleneck-diagnosis method.

---

## 1. Introduction

### 1.1 Context

Small networked devices often run a real-time operating system (RTOS) with a compact
TCP/IP stack whose memory is fixed when the firmware is compiled. lwIP is one such stack,
designed to provide TCP/IP within a few tens of kilobytes of code and little RAM
[Dunkels 2003]. RT-Thread is an open-source RTOS that ships lwIP as its default stack and
adds a socket abstraction layer over it [RT-Thread].

In lwIP the sender's resources are compile-time constants. `TCP_SND_BUF` bounds the bytes
the application may have handed to TCP that the peer has not yet acknowledged.
`TCP_SND_QUEUELEN` bounds the number of packet buffers (pbufs) queued on one connection.
`MEMP_NUM_TCP_SEG` sizes the global pool of segment descriptors. All three are chosen
before deployment, and nothing at run time reports which of them, if any, holds a transfer
back.

General TCP reasoning gives a ceiling. A sender cannot keep more data in flight than the
smallest of its congestion window, the peer's advertised window and its own send buffer,
so with one of them fixed, throughput cannot exceed that window divided by the round-trip
time (RTT) [RFC 7323 §1; Semke et al. 1998]. The ceiling does not say what happens inside
a particular implementation: whether the buffer is actually full, whether queued data is
waiting to be transmitted, or whether something else (the application, the emulator, the
host) is slower.

### 1.2 Problem

Throughput alone cannot separate these cases. A rate close to `TCP_SND_BUF/RTT` is
consistent with a full send buffer, but a matching number is a correlation, not an
observation of the buffer. This work therefore observes the sender's internal state. It
samples the lwIP protocol control block (PCB) of the transfer — free send-buffer space
(`snd_buf`), unsent bytes, bytes in flight, the congestion window (`cwnd`) and the peer's
window (`snd_wnd`) — periodically during the transfer, and combines that with controlled
changes of two parameters: the configured buffer size and the added path delay.

### 1.3 Research question and working scope

The registered research question of the project is:

> Under controlled RTT, which sender-side mechanism(s) limit bulk TCP throughput in this
> RT-Thread/lwIP configuration — send buffer under-occupied, occupied but unsent, or sent
> but released more slowly than the delay implies — judged from the sender's own joint PCB
> state rather than from throughput correlation?

The analysis answers it within a working scope that is narrower in causal ambition
(protocol `alpha-1`, §1):

> In this RT-Thread/lwIP implementation under the specified virtualized testbed, how do
> configured send-buffer capacity and added path delay affect receiver goodput, what
> sender states are observed, and which explanations are supported or remain unresolved?

Observed sender states are measurements. The mechanism behind them is an interpretation,
which may remain inconclusive when the measurements are sound. Chapter 6 keeps the two
apart, and "inconclusive" is treated as a valid outcome.

### 1.4 Objectives

- **O1 — Internal-state observation.** Build an in-transfer sampler of lwIP sender state
  on RT-Thread that reads the PCB outside the data path, with a sampling schedule that can
  be checked after each run.
- **O2 — Protocol.** Define and implement a pre-registered measurement protocol with
  explicit validity gates, coverage rules and a bounded replacement policy.
- **O3 — Controlled interventions.** Measure receiver goodput and sampled sender state
  while changing `TCP_SND_BUF` (8196, 16384, 32768 bytes) and the added delay (50, 100,
  200, 500 ms), six accepted repetitions per cell, plus a set without added delay and a
  control comparing the stock queue/segment limits with the pinned ones.
- **O4 — Interpretation within limits.** State which explanations of the observations the
  evidence supports, which it rejects and which it leaves open, separating measurement,
  source-code deduction and interpretation.
- **O5 — Limits of inference.** Document what the virtualized testbed, the sampling
  instrument and the host telemetry can and cannot establish.

### 1.5 Scope and contribution

The study uses one stack (lwIP 2.0.3 in RT-Thread 5.3.0), one emulated board (QEMU
`vexpress-a9`), a TAP link to an Ubuntu host that is itself a VirtualBox virtual machine,
and one-sided constant delay added with Linux `netem`. The workload is netutils-iperf,
which writes 4096-byte blocks in a blocking loop. Real hardware, other stacks, packet loss
and congestion, write size as a factor, and any fitted throughput model are out of scope.
`TCP_SND_QUEUELEN` and `MEMP_NUM_TCP_SEG` are controls held at 44, not factors (§4.2).

The contribution is implementation-specific: an instrument and protocol for observing one
stack's sender state, the measurements they produced on one testbed, and an explicit
account of what those measurements do and do not support. The window-per-round-trip bound
and lwIP's queue rules are documented properties; this work observes them in one
implementation. It does not propose a TCP theory, and it does not validate the sampler or
its three-way state classification as a general bottleneck-diagnosis method: the closed
queue-count study (§5.6) is a counterexample to such a use.

### 1.6 Structure

Chapter 2 introduces the TCP, lwIP and RT-Thread mechanisms needed later and related work.
Chapter 3 describes the instrument and harness, Chapter 4 the experimental method, and
Chapter 5 the results, separating formal measurements from earlier pilots and an
exploratory study. Chapter 6 discusses what the results support, Chapter 7 the
limitations, and Chapter 8 concludes and summarizes how to reproduce the analysis.

---

## 2. Background and related work

### 2.1 What bounds a TCP sender

TCP numbers every byte it sends and the receiver acknowledges the highest in-order byte
received [RFC 9293]. Bytes sent but not yet acknowledged are *in flight*. Three windows
bound them:

- the **receive window** advertised by the peer (`snd_wnd` in lwIP);
- the **congestion window** (`cwnd`), grown by slow start and congestion avoidance and
  reduced on loss [RFC 5681];
- the sender's own **buffer**: data must stay buffered until acknowledged, because it may
  need to be retransmitted.

Without the window-scale option the window field is 16 bits wide, so windows above 65535
bytes cannot be advertised [RFC 7323]. With no other bottleneck, at most one window of
data is delivered per round trip, so throughput is bounded by `W/RTT`, where `W` is the
smallest of the three limits. This bandwidth-delay-product argument underlies TCP's
high-performance extensions [RFC 7323 §1] and automatic send-buffer tuning, which grows
the buffer until it stops being the bound [Semke et al. 1998].

The bound is a ceiling. A sender reaches it only if the application keeps the buffer
supplied, the stack transmits promptly and nothing else (CPU, scheduling, emulation) is
slower.

### 2.2 lwIP's sending path

lwIP offers a raw callback API, a sequential *netconn* API and a BSD-like socket API
layered on netconn [Dunkels 2003]. A dedicated `tcpip_thread` runs the protocol core. With
`LWIP_TCPIP_CORE_LOCKING=1` (the case here), an application thread calls into the core
directly while holding the *core lock* (`tcpip.c:333`), and `tcpip_thread` holds the same
lock while it processes each queued message, including received packets (`tcpip.c:96–102`).

**Per-connection state.** The fields used in this work are (`lwip/tcp.h`, lwIP 2.0.3):

| Field | Meaning (source) | Unit |
|---|---|---|
| `snd_buf` | "Available buffer space for sending" — free capacity, not occupancy (`tcp.h:271`) | bytes (`u16_t` here) |
| `snd_queuelen` | "Number of pbufs currently in the send buffer" (`tcp.h:273`) | pbufs |
| `unsent`, `unacked` | lists of segments queued but not sent, and sent but not acknowledged | segments |
| `cwnd` | congestion window, incremented in units of `mss` (`tcp_in.c`; `01` F09) | bytes |
| `snd_wnd` | peer's advertised window | bytes |
| `snd_nxt`, `lastack` | next sequence number to send; highest acknowledged | sequence numbers |

`snd_nxt − lastack` is the number of bytes in flight. `snd_buf` starts at `TCP_SND_BUF`,
falls as data is written and rises when ACKs release acknowledged bytes
(`tcp_in.c:1248`). `snd_buf == 0` therefore means the configured byte capacity is fully
committed to unsent or in-flight data.

**Byte capacity and queue capacity are different resources.** `snd_buf` counts bytes;
`snd_queuelen` counts pbufs on the unsent and unacked lists; `MEMP_NUM_TCP_SEG` is a
global pool of segment descriptors shared by all connections. How many pbufs a given
number of bytes occupies depends on how the data was written and segmented: a segment
built from one write occupies one pbuf with the socket API's copying writes, a later write
that tops up a partly filled segment can add a chained pbuf, and — with `TCP_NODELAY` set and
no "more data" flag, as in this workload — each small write typically adds a pbuf for few
bytes (otherwise lwIP may copy it into spare room at the end of the last pbuf,
`tcp_out.c:252–262, 672–690`). lwIP's sanity checks require
`TCP_SND_QUEUELEN ≥ 2·⌊TCP_SND_BUF/TCP_MSS⌋` and `MEMP_NUM_TCP_SEG ≥ TCP_SND_QUEUELEN`
(`init.c:301–308`). They are compile-time configuration rules that can be disabled with
`LWIP_DISABLE_TCP_SANITY_CHECKS`; they do not guarantee that the byte limit is reached
before the queue limit. Which limit binds first depends on the write pattern as well as on
the configuration (§4.2, §5.6).

**Blocking writes.** A blocking `send()` on a socket becomes `netconn_write_partly()`
with the copy flag (`lwip_send()`, `sockets.c:999–1003`) and then `lwip_netconn_do_write()`, which the
application thread runs itself under the core lock. It calls
`lwip_netconn_do_writemore()`, which clips the write to the free byte space returned by
`tcp_sndbuf()` (`api_msg.c:1542–1553`) and calls `tcp_write()` with the clipped length.
When no byte space is free, the length is 0: `tcp_write_checks()` accepts it
(`tcp_out.c:316–317`), `tcp_write()` continues (`tcp_out.c:404–407`), no phase queues
anything for a zero length, and `ERR_OK` is returned. If the write is not complete, the application
thread releases the core lock and blocks on a semaphore (`api_msg.c:1672–1677`).

The remainder of a pending write is continued by the stack. When an
ACK acknowledges new data, `tcp_input()` adds the acknowledged bytes to `snd_buf`
(`tcp_in.c:1248`) and then calls the PCB's sent callback (`tcp_in.c:402`). For a netconn
that callback is `sent_tcp()` (`api_msg.c:463`), which calls `do_writemore()` again,
inside `tcpip_thread`, whenever a write is pending (`api_msg.c:348–357`); the slow timer's
poll callback does the same (`api_msg.c:307–315`). The application thread is woken only
when its whole write has been queued or an error ends it. Each *new* write, however,
starts in the application thread and fills whatever byte space is free at that moment. So
the buffer is refilled by both threads: the remainder of a pending write inside
`tcpip_thread`, and each new 4096-byte write — two to eight per buffer on this ladder — from
the application thread. How much each contributes depends on scheduling, which the source
does not determine.

**`ERR_MEM`.** `tcp_write()` returns `ERR_MEM` when the requested length exceeds `snd_buf`
(`tcp_out.c:321–325`), when the pbuf queue is already at `TCP_SND_QUEUELEN`
(`tcp_out.c:333–338`), when the queue would exceed it after this write
(`tcp_out.c:621–625`), or when a pbuf or segment allocation fails (`tcp_out.c`, the
`memerr` paths at 504–629, including `memp_malloc(MEMP_TCP_SEG)` at 178). On the
blocking socket path the first case is not reached, because `do_writemore()` has already
clipped the length to `snd_buf`. So waiting for byte space never produces `ERR_MEM` there;
`ERR_MEM` comes from the pbuf queue or from a memory pool. In either case a blocking
socket does not return the error to the application: `do_writemore()` keeps the write
pending until the sent or poll callback resumes it (`api_msg.c:1591–1611`). From the
application's side, a byte-space wait and a queue refusal both look like a `send()` that
has not yet returned; they differ only inside lwIP.

**`TCP_SNDLOWAT`.** In this port `TCP_SNDLOWAT = TCP_SND_BUF/2` (`lwipopts.h:395`), so it
moves with the buffer ladder. It is evaluated on the write path — in `do_writemore()`
after each `tcp_write()` (`api_msg.c:1565–1569`) and in `sent_tcp()` and `poll_tcp()`
(`api_msg.c:330–331, 364–365`) — but only to raise or clear the socket's
`select()`/`poll()` writability events. It does not decide how much is written or when a
pending blocking write is resumed: `sent_tcp()` resumes a pending write unconditionally.
netutils-iperf uses blocking `send()` and never waits on those events, so in this workload
`TCP_SNDLOWAT` has no effect on how the buffer is refilled (`08`).

### 2.3 RT-Thread

RT-Thread is a preemptive, priority-based RTOS in which a lower number means a higher
priority (`01` F22). In this build:

- `tcpip_thread` runs at priority 10 and the iperf threads at 20 (`01` F20–F21);
- the software-timer thread runs at priority 4. Callbacks of timers created with
  `RT_TIMER_FLAG_SOFT_TIMER` run in this thread, not in interrupt context, so they may
  block on a mutex (`rtconfig.h:77–78`);
- RT-Thread mutexes implement priority inheritance;
- the system tick is 100 Hz, so timer periods are multiples of 10 ms.

Sockets reach lwIP through two layers. The POSIX file layer (DFS) maps a file descriptor
to a vnode; the socket abstraction layer (SAL) maps that vnode to its own socket
[RT-Thread]; only then is lwIP's internal socket reached. No public function returns the
`tcp_pcb` of an application file descriptor, so this work adds a minimal accessor (§3.2).

### 2.4 Emulation and link shaping

QEMU emulates a target machine by dynamic binary translation [Bellard 2005]. The
`vexpress-a9` machine models an ARM Cortex-A9 board, but its timing is that of the
translated code on the host, not that of a real Cortex-A9. Here the host is an Ubuntu
virtual machine with two virtual CPUs under VirtualBox, so there are two layers of
virtualization between the measured stack and physical hardware. The guest reaches the
host through a TAP device. Linux `netem` adds configurable delay, loss and reordering to
packets leaving an interface [Hemminger 2005]; here it adds only a constant delay to the
host's egress on the TAP device. For a guest→host transfer that is the ACK direction, so
the added delay lengthens the round trip without delaying data packets. The receiver is
GNU iperf 2.1.9 on the host; the sender is the netutils-iperf client in the guest.

### 2.5 Related work: attributing TCP rate limits

Explaining *why* a TCP connection runs at its rate is an established problem; approaches
differ in vantage point.

**Inside the sender's stack, by state accounting.** The TCP Extended Statistics MIB
[RFC 4898] has the stack accumulate the time a connection spends in three sender states:
*receiver-limited* (the advertised window is full), *congestion-limited* (the congestion
window is full) and *sender-limited* (transmission stopped for any other reason, such as
the application or the send buffer). The stack knows why it stopped sending each time it
stops; the cost is that it must account for every transition.

**Outside the sender, by inference from traces.** T-RAT analyses packet traces to infer
the cause of each flow's rate; in the traces studied, network congestion and
receiver-window limits were the most frequent causes [Zhang et al. 2002]. Inference from
packets needs no access to the endpoints but cannot see the sender's buffers.

**Buffer sizing.** Automatic socket-buffer tuning [Semke et al. 1998] starts from the
observation that a fixed send buffer, not the network, often bounds throughput on
long-delay paths, and grows the buffer with the congestion window.

This work reads the sender's own state, like the MIB, but does not modify the data path:
it samples the PCB periodically from a separate thread, so it obtains snapshots rather
than complete state-time accounting. Its three-way classification (§3.4) resembles the
MIB's states but is decided by free byte space and the unsent list at the sampling
instant, not by the event that stopped transmission; §6.6 explains why this matters.

---

## 3. Implementation

### 3.1 Measurement chain

```
 guest (QEMU vexpress-a9, RT-Thread 5.3.0)          host (Ubuntu VM, 2 vCPU, VirtualBox)
 ┌─────────────────────────────────────────┐        ┌──────────────────────────┐
 │ netutils-iperf client: send(4096 B)     │ data → │ tap0 ──► GNU iperf 2.1.9 │
 │   blocking loop                         │───────►│   server, -i 1 -y C      │
 │ SAL / DFS sockets ──► lwIP 2.0.3 (PCB)  │        │                          │
 │   ▲ core lock                           │◄───────│ netem delay on tap0 root │
 │ instr.c soft-timer sampler (20 ms)      │ ← ACKs │ (host egress = ACK path) │
 │   └─ accumulators + 8192-slot trace     │        │ hostmon.py (1-s loop)    │
 └─────────────────────────────────────────┘        └──────────────────────────┘
        console (msh) ◄── tmux pipe-pane ──► run_formal.sh / collector
```

The guest sends; the host receives. Receiver goodput is measured on the host; sender
state is measured in the guest. The two sides are connected by the TAP link and by the
guest console, which the harness drives through `tmux`.

### 3.2 Reaching the connection's PCB

No public lwIP or RT-Thread function returns the `tcp_pcb` behind an application socket.
The instrument resolves it in three steps (`01` F24–F26):

1. the application file descriptor → `fd_get()` → `dfs_file->vnode->data`, which holds
   the SAL socket index;
2. `sal_get_socket()` → `sal_socket->user_data`, which holds lwIP's socket number;
3. a new eleven-line accessor, `lwip_get_tcp_pcb()` (`sockets.c:410`), which looks up
   lwIP's socket and returns `sock->conn->pcb.tcp` for TCP connections only.

The accessor is the only change to lwIP. It is read-only and not called on the data path.

The workload is changed in three lines (`iperf.c`): an `#include "instr.h"`, a call to
`instr_attach_client_socket(sock)` right after `connect()` succeeds, and a call to
`instr_detach_client_socket(sock)` just before `closesocket()`. `iperf.c` lives in the
build system's ignored `packages/` directory, so the three lines are kept as a tracked
patch against upstream commit `b77ba3f`, with a script that rebuilds and verifies the file
byte for byte (sha256 `0f978aaa…`, `experiment/deps/`).

### 3.3 The sampler

**Trigger.** The sampler is an RT-Thread software timer created at boot with
`RT_TIMER_FLAG_SOFT_TIMER | RT_TIMER_FLAG_PERIODIC` and started at attach. Its callback
runs in the timer thread (priority 4). The period is set from the console
(`instr_interval`); the firmware default is 100 ms and the formal protocol sets 20 ms
(2 ticks) at every boot and checks the read-back.

Two other triggers were tried and rejected:

- **`tcp_poll`** fires when the PCB's poll counter reaches its interval. The counter is
  reset on every processed ACK (`tcp_in.c:1203`), so during a continuously acknowledged
  transfer the callback never fires; a 30-s live transfer produced zero samples (`01`
  F27–F28).
- **`tcp_sent`** fires from `tcp_input()` only when an incoming segment acknowledges new
  data, after the acknowledged bytes have been added to `snd_buf` (`tcp_in.c:1248`, then
  402). Its rate is therefore the rate of new-data ACKs, which changes with the throughput
  under study, so the expected sample count would no longer follow from duration and
  interval. It would also sample only at ACK arrivals: the intervals between ACKs, in
  which the buffer may stay full, would never be sampled, and the state at each ACK would
  be seen either just after the release of bytes or just after the refill, depending on
  whether the sampler ran before or after the netconn continuation. Finally, a PCB has a
  single sent-callback slot, already used by the netconn layer's `sent_tcp()`
  (`api_msg.c:463`), so a sampler there would have to wrap the write path's own callback
  (`08`).

A periodic timer avoids these problems by design: its firing does not depend on packets,
ACKs or lwIP's timers. The actual sampling instant still depends on the timer thread being
scheduled and on acquiring the lwIP core lock.

**Lock discipline.** Each firing:

1. takes `LOCK_TCPIP_CORE()`;
2. validates the saved PCB pointer;
3. copies the needed fields into locals, including the walks of the `unsent` and
   `unacked` lists;
4. releases the lock;
5. only then updates the accumulators and the trace.

No PCB memory is read outside the lock, and no accumulator arithmetic runs inside it.
Because `tcpip_thread` holds the same lock for the whole processing of each received
packet (§2.2), a sample never falls between an ACK's release of bytes and the
continuation of a pending write in the sent callback. It observes the state between
complete stack operations.

**Validation.** Between two firings the connection can close and its PCB memory be reused.
A pointer is accepted only if it is still in lwIP's `tcp_active_pcbs` list *and* its
local/remote port pair equals the pair recorded at attach. A failed validation increments
`stale_count` and records no sample. `stale_count` was 0 in every run, so the guard is
unexercised; it is not shown to be unnecessary.

**What is recorded.** Per sample: `snd_buf`, `cwnd`, `snd_wnd`, `snd_queuelen`, bytes on
the `unsent` list and bytes in flight (`snd_nxt − lastack`), stamped with the guest tick.
Samples go to an 8192-slot ring (enough for a 60-s run at 20 ms) and to running
accumulators: minima, maxima, means, counts per state, `snd_queuelen` high-water,
retransmission activity (`nrtx`), and the first and last sample ticks. `instr_dump` prints
the accumulators as one JSON line, assembled from several calls because `rt_kprintf`
silently truncates output beyond `RT_CONSOLEBUF_SIZE` = 256 bytes (`01` F29);
`instr_trace` prints the ring as CSV. The instrument does not export the port pair it
recorded at attach.

**Tiers.** A runtime switch selects `off` (the timer is never started), `floor` (O(1)
field copies) or `full` (adds the segment-list walks). The formal protocol uses `full`.

### 3.4 Sender-state categories

Each sample is classified in this order (`instr.c`, sampler callback):

| Raw field | Rule | Label used in this thesis |
|---|---|---|
| `mech_app_limited` | `snd_buf > 0` | **byte space free** |
| `mech_unsent_pending` | `snd_buf == 0`, `unsent` non-empty | **bytes exhausted, unsent queued** |
| `mech_ack_pending` | `snd_buf == 0`, `unsent` empty | **bytes exhausted, all sent** |

The raw names are kept so that results can be traced to the firmware; they are not used
as claims. "App limited" overstates what the first test shows: free byte space at one
instant does not show that the application failed to supply data (§5.6, §6.6). The second
and third categories exist only when the first does not apply, so they are not counts of
all samples with unsent or unacknowledged data; those come from separate fields.

The formal analysis recomputes the categories from the trace, so that the first 3 s of
each run can be excluded. In the trace the second test is "unsent bytes > 0", which can
differ from "unsent list non-empty" only for a zero-length queued segment. Each attempt
compares the whole-run trace classification with the firmware's counters
(`trace_vs_dump_mech_match`).

### 3.5 Self-checks and their limits

The sampler records its first and last tick and its sample count. For an interval of *k*
ticks, a sampler that never missed a firing satisfies `count = span/k + 1` exactly. Every
attempt is checked against this: more than 0.5 % of samples missing, or any gap above
twice the interval, makes it invalid. The check shows only that the sampler kept pace with
the *guest's own tick*; it says nothing about agreement with host time (§7.3).

### 3.6 Cost of sampling: historical evidence

The sampler's effect on throughput was measured in Phase 0, before the formal protocol,
in two comparisons at one cell (`TCP_SND_BUF` 8196, 50 ms netem delay). Each comparison
interleaved its arms inside a single QEMU boot, used 22-s connections and took the
whole-connection throughput from iperf's summary row. The values below are recomputed
from the raw captures (`results/phase0_sampler_cost.md`,
`experiment/scripts/phase0_sampler_cost.py`).

**OFF versus FULL at 20 ms** (P0-C-3, `12`), five cycles; the formal protocol's interval
and tier:

| Arm | n | mean (bit/s) | median | CV | range |
|---|---|---|---|---|---|
| OFF (timer not started) | 5 | 1 233 419 | 1 237 545 | 1.51 % | 1 201 787 – 1 251 523 |
| FULL, 20 ms | 5 | 1 242 920 | 1 246 770 | 0.52 % | 1 232 312 – 1 247 325 |

The FULL-20 arm's mean and median were 0.77 % and 0.75 % *above* OFF's. Paired by cycle,
FULL-20 minus OFF ranged from −0.58 % to +3.78 % (median +0.34 %); the largest positive
difference comes from the OFF arm's lowest run. The comparison resolves no cost of
sampling. It also cannot exclude a cost of the order of the paired differences (about half
a percent): five pairs at one cell do not bound a smaller effect, and the sign of a
difference this size carries no information.

**OFF, FLOOR and FULL at 100 ms** (P0-C-2), eight cycles: all-runs means were
1 245 113 / 1 238 056 / 1 234 125 bit/s, i.e. −0.57 % for FLOOR and −0.88 % for FULL
relative to OFF; medians were within 0.4 % of each other. The all-runs means are ordered
OFF > FLOOR > FULL, which is the order a per-sample cost would produce, so they neither
demonstrate nor rule out a cost. (The Phase 0 record argued the opposite — that FULL
below FLOOR showed the differences to be noise — and that argument is withdrawn: `05`
row 20.) The FULL and FLOOR deficits come mainly from two runs with short throughput
collapses; excluding them brings the tiers within 0.3 %, but that exclusion was decided
after seeing the data.

**Limits of this evidence.** It is historical: an earlier build of the sampler, one cell
with low emulator load (QEMU used 0.13–0.15 CPU-seconds per wall-clock second at L0/50 ms in
the formal runs, `results_tables.md`), n = 5 or 8 per arm, 22-s whole-connection throughput, and no formal
validity gates. The `full` tier walks the segment lists, whose length grows with the
buffer, and the cost of the walk relative to the emulated CPU's spare time was not
measured at L1/L2, at other delays, or at 0 ms, where the emulator is busiest. The formal
campaign has no unsampled arm. So the claim is: at L0/50 ms, no throughput effect of 20-ms
FULL sampling was resolved, at a resolution of roughly half a percent; elsewhere the cost
is not measured.

### 3.7 Harness and evidence

The formal harness (`experiment/scripts/`) runs one attempt per QEMU boot. `run_formal.sh`:

1. runs preflight checks: tools, `tap0`, the netem wrapper, image hash, the `iperf.c`
   dependency, no other QEMU/iperf/build running, port free;
2. applies the delay through the only permitted interface (`sudo -n tfg-set-netem`) and
   verifies its representation (for 0 ms there is no netem qdisc at all and the kernel
   default `fq_codel` is root);
3. boots the registered image, verifying its sha256, with the console captured from the
   first byte by `tmux pipe-pane`;
4. pings the guest (10 probes), sets the 20-ms interval and the FULL tier, and resets the
   accumulators with the attempt's run_id;
5. starts a dedicated iperf server for this attempt, identifies the QEMU and iperf
   processes from this attempt's own tmux panes, and starts `hostmon.py`;
6. snapshots the qdisc counters and starts the client;
7. stops the transfer when both clocks have reached 60 s, or at the 180-s watchdog (§4.4);
8. snapshots the qdisc counters again, collects two dumps and the trace, and parses the
   console.

Each attempt directory keeps every raw file: console log, boot banner, dumps, trace, host
CSV and stderr, qdisc snapshots, ping output, host process snapshot, telemetry and
metadata. The single formal collector, `collect_run_meta.sh`, classifies each attempt. A
driver walks the fixed schedule, applies the replacement rules (§4.5) and appends one row
per attempt to an append-only ledger. Firmware images were built once, before
measurement, with their effective configuration verified through the compiler's
preprocessor; their hashes are tracked, the ELF files are not.

**Connection identity.** Under `alpha-1` the host side establishes which connection is
measured: a dedicated receiver per attempt, and exactly one connection from the guest's
address to the receiver port in its capture. Nothing tied that connection to the guest
socket the sampler attached to; in each attempt the guest ran one client, so the
correspondence holds by construction but was not checked against evidence (`11` N13). A
prospective amendment, `alpha-1.1` (`alpha_protocol.md` §9), closes this for future
attempts: after the transfer the runner lists the guest's own TCP PCBs (`netstat`), and
the collector requires exactly one guest connection to the receiver whose local port
equals the client port in the host capture. It is fixture-tested but has not run on a
live attempt, and it does not apply to the 114 recorded attempts.

**Host telemetry.** `hostmon.py` runs a loop that aims at one iteration per second. Each
iteration reads cumulative counters — the execution time and scheduling wait
("run-delay") of all QEMU threads from `/proc/<pid>/task/*/schedstat`, and the VM's CPU
states from `/proc/stat` — and writes their change since the previous iteration. A row is
therefore an amount *per observation interval*. When an iteration runs late, the next row
covers a longer interval: no execution or waiting time is lost, only time resolution. Row
timestamps are whole seconds (truncated iteration start times), so an interval's length is
known only to about ±1 s. The analysis uses only rows that lie between the attempt's
`iperf -c` and its stop command, so idle seconds before and after the transfer do not dilute
the rates. These are the Ubuntu VM's own accounting quantities; inside a virtual machine
they do not measure physical CPU use.

---

## 4. Experimental method

### 4.1 Factors and cells

| Set | `TCP_SND_BUF` (B) | Added delay (ms) | Cells | Accepted reps per cell |
|---|---|---|---|---|
| main | 8196 (L0), 16384 (L1), 32768 (L2) | 50, 100, 200, 500 | 12 | 6 |
| platform | L0, L1, L2 | 0 | 3 | 6 |
| pinning control | STOCK 8196/22/40, PINNED 8196/44/44 | 50, 500 | 4 | 6 |

The 19 cells and 114 accepted repetitions come from the matrix registered on 2026-10-08
(`run_matrix.csv`).

`TCP_SND_BUF` is the probe: the registered design varies the configured byte capacity and
holds the pbuf-queue and segment-pool limits fixed, so that changes can be attributed to
byte capacity (`08`). The ladder points are the shipped value 8196, its doubling 16384,
and 32768. 32768 is the largest value tested; 65536 cannot be used because `snd_buf` is a
16-bit field and 65536 truncates to 0 (`01` F33), and values between 32768 and 65535 were
not built. In 4096-byte application writes the ladder is 2, 4 and 8 writes per buffer
(8196 = 2 × 4096 + 4).

**Delay.** "Added delay" is the configured one-way netem delay on the host's egress to
the guest, which for this direction is the ACK path. The legacy column name `rtt_ms`
denotes this configured value, not a measured RTT. 0 ms means no netem qdisc is present;
it does not mean a zero round-trip time (the idle ping RTT at 0 ms was 0.8–0.9 ms).

**Controls.** `TCP_SND_QUEUELEN` and `MEMP_NUM_TCP_SEG` are held at 44 in the main and
platform sets: the minimum the sanity check requires for 32768
(`2·⌊32768/1460⌋ = 2·22 = 44`). The pinning control compares that choice with the shipped
22/40 at two delays; it is an external-validity check, not a factor. `TCP_WND` (2048, the
guest's receive window, irrelevant for sending), MSS 1460, no window scaling, the 4096-B
blocking write loop with `TCP_NODELAY` as set by upstream iperf, and the 20-ms FULL-tier
sampler are fixed.

### 4.2 Why the queue and segment limits are controls

The design treats `TCP_SND_QUEUELEN` and `MEMP_NUM_TCP_SEG` as limits that should not bind
for this workload, so that the buffer ladder varies one resource. This is an expectation,
not a source-code guarantee: the sanity check provides about two pbufs per full-size
segment's worth of buffer, but the number of pbufs the data actually occupies depends on
the write pattern (§2.2). An earlier design note derived "about 5.6 pbufs at the
baseline" from full-MSS segmentation; the formal runs sampled 12–13 (`08`, corrected).

What the formal runs provide is the sampled `snd_queuelen` maximum in every cell. It is
sampled evidence of headroom. It does not exclude brief refusals between samples, nor
refusals of a write whose projected queue length would exceed the limit while the
committed length is below it (`tcp_out.c:621`). The segment pool is not sampled at all.

### 4.3 Schedule

The schedule was generated once from the matrix with seed 20261130
(`formal_schedule.csv`) and fixed before measurement. It has six rounds. Round *r*
contains repetition *r* of every main and platform cell, grouped in one block per
firmware image, with blocks in seeded random order and the five delays in seeded random
order within a block; then the pinning-control round, a STOCK block and a PINNED block in
seeded order, each with its two delays in seeded order. Each attempt boots a fresh QEMU.
PINNED uses the L0 image, which has the same configuration. Every attempt verifies the
booted image's hash and records the harness commit.

### 4.4 Windows, clocks and coverage

**Primary goodput (host clock).** Receiver bytes in host seconds `[3,60)` of the attempt's
single connection, multiplied by 8 and divided by 57 s. This requires exactly the 57
per-second rows that start at 3, 4, …, 59 s. Zero-byte seconds count as zero; the trailing
partial row and the whole-connection summary are never used as interval rows. A missing or
misaligned row makes the metric unavailable and the attempt invalid; there is no fallback
to a whole-connection mean.

**Sender state (guest clock).** The window is `[t0 + 3 s, t0 + 60 s)` in guest ticks, where
`t0` is the first sample. The 3-s discard covers the start-up transient, which ended
within 2 s at every point characterized in Phase 0 (`12`), and the connection-start burst,
which ended by 1.5 s at the slowest pilot cell (`13`).

**No alignment between the two.** The windows have different origins (the receiver's
connection start and the sampler's first sample) and different clocks, and the relative
rate of the clocks is not measured. Results are stated per clock, and no quantity is
computed that needs the two to be aligned.

**Coverage contract (`11` N19, `alpha-1`).**

- The guest span from first to last sample must be ≥ 59.0 guest-seconds, otherwise the
  attempt is invalid. Passing the floor is not called complete coverage.
- The transfer is stopped only when the host CSV has a row ending at ≥ 60 s *and* the guest
  has printed its 12th five-second report.
- A 180-s host watchdog bounds each transfer; if it fires, the attempt is invalid.

### 4.5 Validity classes and replacement

An attempt is `INVALID` if any registered gate fails:

- **identity:** wrong image, configuration, run_id or connection;
- **coverage:** N19, the host window, the stop rule, missing artefacts;
- **instrument:** zero samples, timing drift, gaps, bounds, stale PCB, an incomplete trace,
  failed read-backs or detach;
- **network path:** wrong netem representation before or after the transfer, or any qdisc
  drop or overlimit, counted as a delta between the attempt's own snapshots;
- **termination:** guest error lines or host iperf errors.

`VALID_ANOMALOUS` is a compliant attempt flagged by the N8 detector, which looks for a 5-s
bin of host goodput below 80 % of the run's median after the discard. Anomalous attempts
are kept and enter all aggregates. Everything else is `VALID_NORMAL`.

An `INVALID` attempt gets at most one replacement, under a new run_id; a second `INVALID`
attempt in the same slot exhausts the slot and halts the driver. Failures before
`iperf -c` produce no observation and are recorded but not counted. No attempt is replaced
for its outcome, and no repetition is added.

### 4.6 Verification before measurement

Before measurement, `tests/test_alpha.sh` (then 25 checks) covered: the N19 floor
(5900 ticks = 59.00 s passes, 5899 fails); the host window's byte arithmetic including
zero rows; classification of a real compliant collapse as `VALID_ANOMALOUS` and of drop
deltas, a wrong image, a watchdog stop and a wrong 0-ms representation as `INVALID`;
reproduction of archived pilot figures; and identity and resume behaviour. Two readiness
runs outside the formal set (L2 at 0 ms and at 500 ms) exercised the live path and both
passed first time. The Beta revision added nine checks for the closed dataset, the `alpha-1.1`
connection cross-check and a missing protocol version (34 in total, all passing).

### 4.7 Analysis

Runs are the unit of replication; samples within a run are temporally correlated and are
not treated as independent. Per cell the registered analysis (`alpha_protocol.md` §7)
reports attempts and validity counts; each run's primary goodput; mean, SD (n−1), CV,
minimum and maximum; per-run guest-window category fractions with counts and denominators,
and their mean and SD across runs; window summaries of `snd_buf`, `snd_queuelen`, `cwnd`,
`snd_wnd`, in-flight and unsent bytes; and whether the nominal precision objective was met
(95 % half-width `t·s/√n ≤ 2` percentage points per category per cell, `12`). No
hypothesis tests are run.

The Beta revision added descriptive quantities that are **not** part of the registered
analysis and were chosen after seeing the data (`alpha_protocol.md` §9): per-run ranges of
the host-side reference ratio, whole-buffer quantization of the host window, host
telemetry normalized by elapsed time, and the overlap of N8 bins with late telemetry
intervals. They describe the data; none changes a classification.

---

## 5. Results

All numbers in this chapter come from `experiment/scripts/analyse_formal.py` and committed
evidence: tables in `docs/tfg_alpha/results/results_tables.md`, per-run values in
`results/run_table.csv`, per-cell values in `results/cell_summary.csv`. Section 5.6 reports
evidence from outside the formal campaign and is kept separate.

### 5.1 Campaign execution and coverage

The 114 registered slots were filled by 114 attempts on 2026-11-30 under protocol
`alpha-1` (protocol `e8dc15e`, harness `bcfd4ec`, driver fix `88079bc`; data commits
`baf8379`, `68a98e3`, `ddae6c9`).

| Class | Attempts |
|---|---|
| `VALID_NORMAL` | 94 |
| `VALID_ANOMALOUS` | 20 |
| `INVALID` | 0 |
| `ABORTED_PREMEASUREMENT` | 0 |

No replacement was needed and no slot was exhausted.

**Coverage.** Every accepted attempt has all 57 host rows of the `[3,60)` window, none
with zero bytes. Guest spans were 60.08–66.24 s, all above the 59.0-s floor, and in every
attempt the last window sample lies within one interval of the nominal window end. Each
window held 2849–2850 samples. qdisc drop and overlimit deltas were 0, and the whole-run
classification recomputed from the trace equalled the firmware's counters in every
attempt.

**Anomalous attempts.** All 20 are retained.

- **4 attempts at 500 ms** (L0 once, L2 three times) are flagged only in the run's *last*
  5-s bin (worst bin 76.0–78.0 % of the median). The dual-clock stop lets the host
  connection run slightly past 60 s, so the last bin contains a partial row of about
  0.3 s, which pulls the bin's mean below the 80 % threshold while every full second in
  the window carries exactly two buffers (e.g. `fa_P1L2500_r1_a1`). This is the detector
  artefact predicted in `11` N16.
- **16 attempts at 0 ms** (all 12 PC-L1/PC-L2 runs and 4 of 6 PC-L0 runs) contain interior
  dips: each has at least one flagged interior bin (29 interior bins in all, at 55.6–79.9 %
  of the run median). Eight further flags at 0 ms fall in the connection's last bin, the
  same trailing-bin artefact as at 500 ms. The cause of the interior dips is not identified
  (§6.5). The host
  telemetry does not single them out: the monitor's loop ran late through most of every
  0-ms run, and late intervals overlapped 25 of the 37 flagged bins but also 182 of the
  184 unflagged bins of the same runs (`results_tables.md`, N8 section).

No main-grid or pinning attempt at 50–200 ms was flagged.

**Recorded deviation.** One `git add` issued outside the harness ran during
`fa_P1L2050_r2_a1`, at host t ≈ 49 s. That attempt's telemetry shows no departure from the
other runs of its cell (QEMU run-delay at most 86 ms in any 1-s interval, against up to
97 ms in the cell; per-second goodput 4.5–5.0 Mbit/s across the window). It is `VALID_NORMAL` under the registered gates and was not reclassified.

### 5.2 Goodput in the main grid

![Figure 1. Receiver goodput by send-buffer size and added delay (main grid). Each dot is one accepted run; bars are cell means; the dashed reference is TCP_SND_BUF·8/RTT_ping. Log scale.](../tfg_alpha/results/figures/fig1_goodput_main.svg)

*Figure 1 — every run of the main grid (`results/figures/fig1_goodput_main.svg`).*

| `TCP_SND_BUF` | 50 ms | 100 ms | 200 ms | 500 ms |
|---|---|---|---|---|
| 8196 (L0) | 1.2356 ± 0.0036 | 0.6361 ± 0.0015 | 0.3233 ± 0.0002 | 0.131136 (all 6) |
| 16384 (L1) | 2.4676 ± 0.0146 | 1.2713 ± 0.0028 | 0.6461 ± 0.0009 | 0.262144 (all 6) |
| 32768 (L2) | 4.9083 ± 0.0220 | 2.5449 ± 0.0046 | 1.2924 ± 0.0006 | 0.524288 (all 6) |

*Mean ± SD (n − 1) of the six runs' host `[3,60)` goodput, in Mbit/s (10^6 bit/s).*

**Precision.** Run-to-run CV is 0.04–0.59 % in the main grid at 50–200 ms. At 500 ms all
six runs of each cell are identical; §5.2.2 explains why this is a property of the metric.

**Buffer.** At each delay, doubling `TCP_SND_BUF` doubled goodput: L1/L0 = 1.997–1.999
against a buffer ratio of 16384/8196 = 1.999, and L2/L1 = 1.989–2.002.

#### 5.2.1 Host-side reference: one buffer per idle-ping round trip

The reference is `TCP_SND_BUF·8/RTT_ping`, where `RTT_ping` is the median of ping probes
2–10 sent from the host to the guest before the transfer. Probe 1 is excluded because it
carries the ARP exchange and reads about twice the delay (e.g. 107 ms at 50 ms, 406 ms at
200 ms). This estimator was chosen at analysis time; the registered `measured_rtt_ms` is
the 10-probe average including probe 1, which overstates the RTT by about 10 % and gives
ratios of 1.06–1.12. Ping's echo request leaves the host and is delayed by netem, and the
reply is not, so ping crosses the delay in the same direction as the transfer's ACKs. It
is, however, a small packet on an idle path; it does not include the stack's processing of
full-size segments and ACKs, or any queueing behind a buffer's worth of data.

| Delay | goodput / (BUF/RTT_ping), cell means | per run | implied cycle − RTT_ping, cell means |
|---|---|---|---|
| 50 ms | 0.968 | 0.955–0.979 | 1.7 ms |
| 100 ms | 0.982–0.987 | 0.978–0.992 | 1.3–1.9 ms |
| 200 ms | 0.993–0.994 | 0.990–0.996 | 1.2–1.5 ms |
| 500 ms | 1.002–1.004 | 1.002–1.006 | not resolvable (§5.2.2) |

The *implied cycle* is `TCP_SND_BUF·8/goodput`: the mean time per delivered buffer. Calling
it a cycle assumes one buffer is delivered per round trip. At 500 ms that pattern is
directly visible (every per-second row holds whole buffers, §5.2.2); at 50–200 ms the
per-second rows are often not whole multiples of the buffer, because bursts straddle second
boundaries, so the assumption is consistent with the data there but not shown by it.

Resolution limits both columns. Ping prints three significant digits, so probes have
0.1-ms resolution below 100 ms and 1-ms resolution from 100 ms up, and the median of nine
1-ms readings is itself a whole millisecond. The window's buffer count is uncertain by
about one buffer at its edges, which corresponds to about 0.05 ms of cycle at 50 ms,
0.2 ms at 100 ms and 0.7 ms at 200 ms. The 1.2–1.5-ms excess at 200 ms is therefore within
about twice the combined resolution, and the per-run spread at 100 and 200 ms (0.8–2.3 ms)
is of the same order.

#### 5.2.2 Whole-buffer quantization at 500 ms

In all 30 runs at 500 ms (main grid and pinning control), every one of the 57 per-second
rows in the window is an exact multiple of `TCP_SND_BUF`, and the window holds exactly 114
buffers. Delivery is visibly in whole buffers, two per second. A window that holds N whole
bursts is compatible with any mean cycle T with 57/(N+1) < T < 57/(N−1); for N = 114 that
is 495.7 < T < 504.4 ms. The metric therefore cannot distinguish a cycle of exactly 500 ms
from one up to about 4 ms longer, which is larger than the excess measured at shorter
delays. The ratios above 1 at 500 ms (implied cycle exactly 500.0 ms against a ping median
of 501–502 ms) are a consequence of this quantization, not evidence that goodput exceeded
one buffer per round trip. Equal values in all six runs likewise reflect the metric's
resolution (one buffer in 114, 0.88 %), not an absence of variation.

### 5.3 Sampled sender state in the main grid

![Figure 2. Share of guest-window samples with send-buffer byte space free, per run, main grid.](../tfg_alpha/results/figures/fig2_state_main.svg)

*Figure 2 — "byte space free" share per run (`results/figures/fig2_state_main.svg`). The remaining samples are "bytes exhausted, all sent".*

| `TCP_SND_BUF` | 50 ms | 100 ms | 200 ms | 500 ms |
|---|---|---|---|---|
| L0 | 3.32 ± 0.33 | 1.73 ± 0.25 | 0.88 ± 0.06 | 0.38 ± 0.10 |
| L1 | 1.42 ± 0.35 | 0.98 ± 0.43 | 0.50 ± 0.23 | 0.25 ± 0.10 |
| L2 | 5.23 ± 0.76 | 1.80 ± 0.40 | 0.84 ± 0.29 | 0.44 ± 0.11 |

*"Byte space free", % of guest-window samples, mean ± SD over six runs; 2849–2850 samples
per run.*

- **"Bytes exhausted, all sent"** makes up the rest: 94.8–99.7 % of samples (cell means).
- **"Bytes exhausted, unsent queued"** was observed in **none** of the 205 198 main-grid
  window samples (none of all 324 896 window samples). The firmware's whole-run counters
  do record unsent data (1891 samples in total); all of those trace samples lie before
  the window, the latest 1.50 s after the first sample, during the connection-start
  burst (`13`).
- **Precision objective** (95 % half-width ≤ 2 pp): met for "byte space free" and "bytes
  exhausted, all sent" in every cell (largest half-width 0.79 pp, at L2/50 ms). For
  "bytes exhausted, unsent queued" it is **not assessable**: every run is 0, the t-based
  half-width degenerates to zero, and a zero-width interval from zero variance is not
  zero uncertainty (§6.4).
- **Pattern.** "Byte space free" falls with delay at every buffer size. At 50 ms it is not
  monotonic in buffer size (L1 lowest); the 20-ms pilot showed the same ordering
  (`13`: 3.31 / 1.14 / 3.99 %).

Other window quantities (guest `[3,60)`):

- **In flight.** Bytes in flight equalled `TCP_SND_BUF` in the same share of samples as
  "bytes exhausted, all sent". With nothing unsent, in-flight bytes equal the committed
  bytes, so the two should agree; because they come from different fields
  (`snd_nxt − lastack` and `snd_buf`), the agreement is a consistency check on the
  instrument.
- **Congestion window.** `cwnd` was never below `TCP_SND_BUF` in any window sample (lowest
  13 565 bytes, at L0/500 ms, against a buffer of 8196).
- **Peer window.** `snd_wnd` was 65535 in every window sample.
- **Queue length.** The sampled `snd_queuelen` maximum was 12–13 pbufs at L0/L1 and 24–27
  at L2 in the window, and 12–31 over whole runs, against a limit of 44.
- **Retransmission.** The retransmission activity indicator (`nrtx > 0`) was never
  observed. It is an indicator, not a count, and its absence in samples does not show that
  no retransmission occurred.

### 5.4 Platform set (no added delay)

![Figure 3. Receiver goodput without added delay, per run, for the three buffer sizes.](../tfg_alpha/results/figures/fig3_platform_goodput.svg)

*Figure 3 — platform set, no added delay (`results/figures/fig3_platform_goodput.svg`).*

| Quantity | L0 | L1 | L2 |
|---|---|---|---|
| goodput, Mbit/s (mean ± SD) | 31.98 ± 1.47 | 31.42 ± 1.67 | 29.70 ± 1.94 |
| byte space free, % of window samples | 94.87 | 95.96 | 96.43 |
| `snd_buf` ≥ 4096 B, % of window samples | 81.8 | 95.9 | 96.4 |
| mean bytes in flight (window) | 4415 | 4712 | 5349 |
| QEMU execution time, ms per wall-clock s of transfer (per-run range) | 943–952 | 944–957 | 926–950 |
| QEMU run-delay, ms per wall-clock s of transfer (per-run range) | 155–169 | 152–160 | 141–163 |

- **Goodput** did not increase with the buffer. The L2 mean is 7 % below L0's, a
  difference of about 1.2–1.6 run-to-run SDs that six runs do not resolve. CV was
  4.6–6.5 %, ten times the main grid's.
- **Byte space** was free in about 95 % of samples, usually enough for a whole 4096-byte
  write; bytes in flight averaged 4.4–5.3 kB, 16–54 % of the buffer.
- **Emulator execution time.** Summed over QEMU's threads and normalized by the
  wall-clock length of the transfer period, QEMU executed 0.93–0.96 CPU-seconds per second
  in every run, with no trend across buffer sizes. (The Alpha draft reported 0.93–1.79 CPU-s/s and a trend
  with buffer size. Those were medians of per-interval amounts, not rates; at 0 ms many
  intervals were 2–5 s long. `05` row 21.)
- **Monitor lateness.** In every 0-ms run the monitor's 1-s loop ran late: 11–18 late
  intervals per run, the longest 4–5 s, covering 57–87 % of the transfer period, with 23–36
  whole-second stamps absent. The largest QEMU run-delay recorded in one row was
  578–796 ms, but those rows covered 2–5 s; normalized by interval length, the per-interval
  peak was 179–380 ms/s and the transfer-period average 141–169 ms/s.
- **VM accounting.** The VM's `/proc/stat` CPU states summed to 52–59 % of
  2 vCPU × wall-clock time during the 0-ms transfers, against 83–91 % in the runs with added
  delay.
  The reason is not identified. One possible reading is that the VM's virtual CPUs were
  not running for part of that time; no steal time is reported and this was not verified.

These cells characterize this virtualized testbed. They do not estimate what a Cortex-A9
could do.

### 5.5 Pinning control

![Figure 4. Pinning control at 50 ms: STOCK 22/40 against PINNED 44/44, TCP_SND_BUF 8196, per run.](../tfg_alpha/results/figures/fig4_pinning_050.svg)

*Figure 4 — pinning control at 50 ms (`results/figures/fig4_pinning_050.svg`). The 500-ms cells are identical by quantization and are tabulated instead.*

STOCK (`TCP_SND_QUEUELEN` / `MEMP_NUM_TCP_SEG` = 22/40) against PINNED (44/44), both with
`TCP_SND_BUF` 8196:

| | STOCK 50 ms | PINNED 50 ms | STOCK 500 ms | PINNED 500 ms |
|---|---|---|---|---|
| goodput (Mbit/s) | 1.2353 ± 0.0035 | 1.2310 ± 0.0175 | 0.131136 (all) | 0.131136 (all) |
| byte space free (%) | 3.43 ± 0.25 | 3.66 ± 0.42 | 0.35 ± 0.04 | 0.32 ± 0.09 |
| `snd_queuelen` max, whole run | 12 | 12 | 12 | 12 |

- At 50 ms PINNED's mean is 0.34 % below STOCK's. One PINNED run, its sixth repetition
  (`fa_PNPIN050_r6_a1`), reads 1.1969 Mbit/s; without it the arms differ by less than
  their SDs. That run also had the largest difference between host connection length and
  guest sample span (63.3 s against 60.75 guest-s; the stop condition was met last on the
  guest side). This is not offered as the reason for the low value (§6.5). The run passed
  every gate and N8 did not flag it.
- The main-grid L0/50 cell, which uses the same image as PINNED, gives 1.2356 ± 0.0036.
- At 500 ms the arms are identical at the metric's resolution.
- Under STOCK the sampled queue maximum (12 pbufs) stays below its limit of 22.

No equivalence test was designed. "No difference was observed at these two points" is the
extent of the claim.

### 5.6 Evidence from outside the formal campaign

**20-ms supplementary pilot** (`13_pilot_20ms.md`, 2026-10-07, 24 attempts, an earlier
protocol with a host-clock stop). Its 50-ms "byte space free" means (3.31 / 1.14 / 3.99 %
for L0/L1/L2) and its L2/500-ms value (0.32 %) have the same pattern and magnitude as the
formal cells. It is not pooled with the formal data: its stop rule and acceptance criteria
differ.

**Closed queue-count study** (exploratory; commit `2733eeb` on branch
`experiment/queue-count-pilot`, now on the remote; reports copied with provenance in
`docs/tfg_alpha/queue_count_study/`). The study used a modified firmware with diagnostic
hooks on lwIP's write path, `TCP_SND_BUF` 32768 and 100 ms of added delay, and compared
32-byte and 4096-byte writes at `TCP_SND_QUEUELEN` 44 and 88, two attempts per cell.

- **Verdict:** `INCONCLUSIVE`, because its large-write control could not be evaluated. Its
  two supplementary attempts are `INVALID`. None of its attempts is a formal repetition.
- **Observed directly, in its valid attempts:** with 32-byte writes and Q = 44, lwIP
  refused writes because the pbuf queue was at its 44-pbuf limit while ≥ 96 % of the byte
  buffer was free, and 61–66 % of window samples had a write pending on such a refusal.
  The formal three-way rule classified those windows as 100 % "byte space free" (`11` N20,
  audit K3). With 4096-byte writes the queue reached at most 24–25 pbufs and never refused
  a write, consistent with the formal L2 cells' sampled 24–31 pbufs.
- **Clocks:** the guest-span/host-duration ratio was 0.96–1.00 in the study's valid
  attempts (0.73 in one `INVALID` supplementary attempt), and the alignment of its two
  windows was not established (`11` N23).

The raw evidence is retrievable with `git show 2733eeb:<path>` in any clone of the remote
(§8.2).

---

## 6. Discussion

### 6.1 What the main-grid observations support

**Measured.** Across all twelve main cells:

- goodput doubled with each doubling of `TCP_SND_BUF`;
- goodput was 95.5–99.6 % of `TCP_SND_BUF·8/RTT_ping` per run at 50–200 ms, and at 500 ms
  equal to it within the metric's quantization;
- in 94.8–99.7 % of samples the sender had no free byte space and nothing unsent;
- the congestion window and the peer's window were never sampled below the buffer.

**Supported interpretation.** In this grid the binding sender-side limit is the configured
send-buffer byte capacity, held by data in flight awaiting acknowledgement. In the
registered question's terms, the buffer is **not under-occupied** ("byte space free" cell
means at most 5.2 % of samples, per-run maximum 6.6 %), it is **not occupied-but-unsent**
(no window sample had unsent data, §6.4), and it is **occupied by sent data released at
the acknowledgement pace**. The congestion window and the receiver window are excluded as
the binding limit by sampled state. Retransmission is not indicated (§6.2). Host or
emulator saturation is not indicated either: in the main grid QEMU executed 55–455 ms of
CPU time per wall-clock second of transfer, and the largest run-delay was 163 ms in a 1-s
interval. Low CPU time is weak evidence on its own (queue-count audit K5), so this is
"not indicated", not "excluded".

This is the documented `W/RTT` window limit [RFC 7323 §1; Semke et al. 1998], observed
from inside this implementation. It is a confirmation on this platform, not a new
mechanism, and it depends on the sampled state being representative between samples
(§6.4).

### 6.2 Alternative explanations

| Candidate limit | Evidence | Status |
|---|---|---|
| Congestion window | `cwnd ≥ TCP_SND_BUF` in every window sample (lowest 13 565 B at L0/500 ms) | Not the binding limit in sampled state (20 ms) |
| Peer receive window | `snd_wnd = 65535` throughout, above every tested buffer | Not binding for buffers ≤ 32768 |
| Pbuf queue (`TCP_SND_QUEUELEN`) | sampled max 12–31 of 44 | Not observed at its cap; refusals between samples or on projected overflow not excluded |
| Segment pool (`MEMP_NUM_TCP_SEG`) | not sampled | No evidence either way |
| Retransmission | `nrtx > 0` never observed; qdisc drop deltas 0, but on the host→guest (ACK) direction only | No activity observed; an activity indicator, not a count (`11` N10) |
| Application supply | "byte space free" cell means ≤ 5.2 % (per-run max 6.6 %) | The buffer is rarely left with free space; free space is not evidence of application limitation (§6.6) |
| Host/emulator CPU | QEMU 55–455 ms per wall-clock s of transfer; run-delay ≤ 163 ms per 1-s interval (main grid) | Not indicated in the main grid |

### 6.3 The per-cycle excess over the ping reference

The registered question also asks whether data is "released more slowly than the delay
implies". Relative to the idle ping RTT, the mean time per delivered buffer was longer by
about 1.7 ms at 50 ms and 1.2–1.9 ms at 100–200 ms (cell means; per run 0.8–2.4 ms), and
the excess is not resolvable at 500 ms (§5.2.2). At 200 ms it is within about twice the
combined resolution of the ping readings and the window count.

What the excess contains is not identified. The reference and the cycle differ in more
than one way: ping is a small ICMP packet measured on an idle path before the transfer,
while the cycle includes the guest's processing of full-size segments and of ACKs, the
refill of the buffer, the host's ACK generation, and the emulation of all of this. The
source does not narrow these: each new write starts in the application thread (§2.2), so
its rescheduling can enter each cycle two to eight times per buffer, alongside the
continuation of pending writes inside `tcpip_thread`. The guest-side "byte space free"
share falls with delay, from 1.4–5.2 % at 50 ms to under 0.5 % at 500 ms, which is the direction expected if free space after
each ACK lasts a roughly fixed time. But that share is on the guest clock and the cycle on
the host clock, and they are not aligned (§4.4), so no decomposition is attempted.
**Status: INCONCLUSIVE** for the origin of the excess; **SUPPORTED** for the main
send-buffer-limited reading.

The non-monotonic "byte space free" at 50 ms (L1 lowest), reproduced from the pilot, is
not explained either. Two untested candidates are recorded: the buffer geometry
(8196 = 2 × 4096 + 4, so L0 ends each pair of writes with a 4-byte clipped write, while
16384 and 32768 are exact multiples of the write size), and the phase relation between
sampling and cycle (§6.4). **Status: INCONCLUSIVE.**

### 6.4 What periodic sampling can and cannot show

**An observed zero.** "Bytes exhausted, unsent queued" was observed in none of 324 896
window samples, in every run of every cell. That is an observed zero at 20-ms sampling.
It does not show that the state never occurs: an episode shorter than the interval, or one
that recurs at a phase the sampling grid rarely visits, can be missed systematically. The
registered precision objective cannot be assessed for this category, and converting the
zero into an upper bound on the state's share of time would need a sampling model
(independent, uniformly phased samples) that does not hold for periodic sampling of a
periodic process. The observation is reported as a zero at the instrument's resolution,
with no bound attached. Earlier evidence shows that the state occurs and is brief: at
L0/50 ms Phase 0 caught it 5 times per whole 20-s run at a 10-ms interval and never at
100 or 500 ms (`12` P0-C-3), without separating the connection start from the rest of the
run; in the formal runs it was caught only during the connection-start burst.

**Sampling phase.** The configured delays (50, 100, 200, 500 ms) are integer multiples of
the 20-ms sampling period, and the observed cycles are only one or two milliseconds longer
than the delay (on the host clock). If the cycle measured in guest ticks is also close to
a multiple of the period, successive samples revisit nearly the same phases of the cycle,
and the sampled share of a short state can depart from its share of time in a way that
depends on the phase relation rather than on the state. The guest-tick cycle length is
not measured, so this sensitivity is not quantified. One run shows the effect is
plausible: in `fa_P1L2500_r1_a1` the 13 "byte space free" samples fall at offsets (modulo
50 ticks, the nominal 500-ms cycle) that move from 2 to 16–20 ticks across the window,
i.e. the grid met the free-space episode only within a slowly drifting band of phases. The
500-ms and possibly 200-ms state fractions are the most exposed; the 50-ms cells, with
about a thousand cycles per window, the least.

**Between samples.** A sampled maximum below a limit (the queue) or a sampled minimum
above it (`cwnd`) is sampled evidence. It does not exclude short events between samples.

### 6.5 The platform regime (0 ms)

With no added delay the buffer has free byte space in about 95 % of samples, usually enough
for a whole write, and goodput does not rise with the buffer.

**Rejected** for these cells: the configured send buffer as the binding limit. The buffer
is rarely exhausted and more buffer does not help. **Status: SUPPORTED** (as a rejection).

**Not identified:** what does limit the sender. The emulated CPU, host scheduling, and the
host and guest packet paths are all candidates, and the data do not separate them. QEMU's
execution time of 0.93–0.96 CPU-seconds per wall-clock second is consistent with an
emulator execution thread that is close to fully busy, but the figure is summed over all
QEMU threads and accounted by a virtualized kernel, so it does not establish a CPU
bottleneck. **Status: INCONCLUSIVE.**

**Throughput dips and host telemetry.** The 29 interior N8 flags in 16 of the 18 0-ms runs
mark real dips in host goodput (the 8 last-bin flags are the trailing-bin artefact). The host telemetry cannot attribute them. The monitor's loop ran late
through most of every 0-ms run, in flagged and unflagged runs alike, so almost every 5-s
bin overlaps a late interval (§5.1) and the co-occurrence carries no information about
individual dips. A late monitor iteration shows only that the monitor process did not
complete its loop on time. It does not show whether the VM as a whole was descheduled by
the hypervisor, whether processes inside the VM competed for its two virtual CPUs (QEMU
alone used about 0.95 CPU-s/s and the receiver processed about 30 Mbit/s), or both; the
lateness may be a consequence of the 0-ms load rather than an independent disturbance.
The Alpha draft's wording that the dips "coincide with host stalls" is withdrawn (`05`
row 22). **Status: INCONCLUSIVE** for the cause of the dips.

**Clocks.** In this testbed the guest tick is not shown to track host time. In 67 of 96
delayed-cell attempts the stop condition was met last on the guest side, and the host
connection outlasted the guest sample span by up to 2.55 s (`fa_PNPIN050_r6_a1`, the low
pinning run). That is consistent with the guest tick falling behind host time in some
runs, but the comparison involves windows with different endpoints, so it is not a
clock-rate measurement and is not offered as the cause of any result.

This is also the regime in which the raw field name `mech_app_limited` would most mislead
a reader: the instrument shows free buffer space, not an idle application.

### 6.6 What the classification rule can and cannot say

The three-way rule decides on `snd_buf` first, so it is a statement about byte capacity,
not about who is waiting.

- The queue-count study supplies a direct counterexample: a sender held back by the
  pbuf-queue limit with byte space free, which the rule labels "byte space free" (§5.6).
- RFC 4898's sender states are decided by why transmission stopped and require the stack
  to account for every transition. This instrument trades that completeness for no
  data-path changes and sees snapshots at 20-ms intervals.
- Because the sampler takes the core lock (§3.3), it sees states between complete stack
  operations, never the transient inside one ACK's processing.

In the main grid the rule is informative, because almost every sample is in the third
category and the other limits are sampled well clear of the buffer. In the 0-ms regime and
in the small-write case its first category hides the cause. Recording the write path's
wait reason, as the exploratory diagnostic did, would address this; that diagnostic was
not part of the formal protocol. The rule is therefore an implementation-specific
observation aid, not a validated diagnosis method.

### 6.7 Practical reading

For this stack and testbed, at added delays of 50–500 ms, a bulk sender with 4096-byte
writes delivered close to one send buffer per round trip: 8196 bytes gave 1.24 Mbit/s at
50 ms and 0.13 Mbit/s at 500 ms. For a developer the corresponding sizing rule is the
documented bandwidth-delay product, `TCP_SND_BUF ≥ rate × RTT`, subject to lwIP's
constraints: `snd_buf` is 16-bit and the window is not scaled, so `TCP_SND_BUF` must stay
≤ 65535; the sanity checks require `TCP_SND_QUEUELEN ≥ 2·⌊TCP_SND_BUF/MSS⌋` and
`MEMP_NUM_TCP_SEG ≥ TCP_SND_QUEUELEN`; and with small writes the pbuf queue can bind
before the byte buffer (§5.6). The rule is a ceiling and transfers to other platforms only
as such; the measured ratios are specific to this testbed.

The sampler shows on a device whether a transfer is *consistent* with this regime: if
"bytes exhausted, all sent" dominates and `cwnd` and `snd_wnd` exceed the buffer in the
samples, the observations are consistent with the buffer being the binding limit. Short
refusals or stalls between samples are not excluded, and free byte space does not by
itself identify a different cause.

---

## 7. Limitations

### 7.1 Virtualized testbed

- **Two layers of virtualization.** The guest is a QEMU-emulated board inside a 2-vCPU
  VirtualBox VM. Its timing is that of translated code on this host; neither the 0-ms
  goodput nor the per-cycle excess estimates real hardware.
- **Host telemetry is the VM's own accounting.** `hostmon.py` records per-interval amounts
  whose interval length is known only to about ±1 s, and the VM's `/proc/stat` accounted
  for only 52–91 % of wall-clock CPU time depending on the regime. Execution and run-delay
  figures inside the VM do not measure physical CPU use or show whether the VM itself was
  descheduled.
- **Unexplained dips.** Goodput dips at 0 ms, and earlier host-side collapses (`11` N12,
  N22), have no identified cause. The available telemetry cannot attribute them.
- **Delay placement.** Delay is one-sided on the ACK path; data packets are undelayed.

### 7.2 Instrument

- **Sampling resolution.** The sampler is periodic at 20 ms. A sampled zero, or a sampled
  maximum below a limit, does not exclude short events between samples.
- **Sampling phase.** Configured delays are multiples of the sampling period; the
  resulting sensitivity of the state fractions to the sampling phase is not quantified
  (§6.4).
- **Sampling instants** depend on the timer thread being scheduled and on acquiring the
  core lock; states inside one stack operation are never seen.
- **Sampling cost.** Measured only historically, at one cell (L0/50 ms), with no resolved
  effect at about half a percent resolution (§3.6). Not measured at other cells or under
  the formal protocol.
- **PCB-recycling guard.** It never fired, so it is unexercised.
- **Not recorded.** Segment-pool usage, the write path's wait reason, and the port pair
  recorded at attach. Retransmission is visible only as an activity indicator.

### 7.3 Clocks and windows

- **Two clocks.** Host goodput and guest state use different clocks and origins; their
  relative rate is not measured.
- **Span ratio.** Guest span divided by host connection length was 0.960–1.000 per formal
  attempt (0.96–1.00 in the exploratory study's valid attempts; 0.73 in one `INVALID`
  attempt). It compares windows with different endpoints and is not a clock-rate
  measurement.
- **No alignment.** The dual-clock stop guarantees enough collection on both clocks, not
  alignment. No joint quantity is computed (`11` N23).
- **Primary metric resolution.** At 500 ms the metric resolves one buffer in 114 (0.88 %),
  and a 57-s window of whole buffers is compatible with a cycle anywhere in
  495.7–504.4 ms.
- **RTT reference.** The registered RTT is a 10-probe average whose first probe carries ARP
  and overstates the RTT by about 10 %; the median of probes 2–10, used instead, was chosen
  after the data and has 1-ms resolution from 100 ms up.

### 7.4 Scope

- **Configuration.** Three buffer sizes, one write size (4096 B), one stack version, one
  testbed, no loss and no competing traffic.
- **Unseen regimes.** `cwnd` never bound the sender here, so the study says nothing about
  congestion-limited regimes.
- **32768** is the largest value tested, not the largest feasible.
- **Pinning control.** Two points, no equivalence design.
- **Queue-count evidence.** Exploratory: n = 2 per cell, one diagnostic image, verdict
  `INCONCLUSIVE`.

### 7.5 Process

- **N8 artefact.** The N8 detector flags the connection's last bin, which holds the rows
  after the dual-clock stop: the only flag in 4 runs at 500 ms and 8 of the 37 flags at
  0 ms (§5.1). This is harmless here because flags never exclude data, but the detector's
  last bin is not reliable, and dip depths must be read from interior bins.
- **Host intrusion.** One host-side `git add` intruded on a transfer window (§5.1).
- **Connection identity.** In the 114 attempts the host connection was not cross-checked
  against the guest's socket; the `alpha-1.1` cross-check exists only prospectively and has
  not run live (§3.7).
- **Post-data analysis.** The ping-median estimator and the Beta descriptive quantities
  (§4.7) were chosen after seeing the data and are labelled as such.

---

## 8. Conclusions

### 8.1 Conclusions by objective

**O1 — Internal-state observation.** A periodic soft-timer sampler reads lwIP's PCB outside
the data path, through a three-level descriptor translation and an eleven-line read-only
accessor. It produced complete 20-ms traces in all 114 formal attempts, with no
stale-pointer events, no timing drift above 0.5 % of the guest tick count, and trace and
firmware counters in agreement. Two simpler triggers were shown unsuitable for documented,
source-level reasons. Its throughput cost was not resolved at the one cell where it was
measured (§3.6).

**O2 — Protocol.** Protocol `alpha-1` fixed per-clock windows, a 59-s coverage floor, a
dual-clock stop, named validity gates, a bounded replacement rule and a seeded schedule
before measurement. Implemented as a tested harness, it produced 114/114 accepted
repetitions without an invalid attempt. A residual identity gap (host connection not
cross-checked against the guest socket) is closed prospectively by `alpha-1.1`, not yet
exercised live.

**O3 — Controlled interventions.** Goodput and sampled state are reported for all 19
cells, with every run shown and every anomaly retained (§5).

**O4 — Interpretation within limits.**

- **Supported:** at 50–500 ms of added delay the configured send-buffer byte capacity is the
  binding sender-side limit in this implementation and testbed; the buffer is full of
  in-flight data awaiting ACKs, and goodput is 95.5–99.6 % of one buffer per idle-ping RTT
  at 50–200 ms (post-data estimator) and equal to it within quantization at 500 ms.
- **Supported (rejection):** at 0 ms the send buffer is not the binding limit.
- **Inconclusive:** the origin of the 1–2-ms per-cycle excess over the ping reference; the
  non-monotonic byte-space share at 50 ms; the limit at 0 ms; the cause of the 0-ms
  throughput dips.
- **Rejected or narrowed:** "byte space free" read as application limitation; sampled
  headroom read as proof that a limit never bound; an observed zero read as zero
  uncertainty; host-telemetry co-occurrence read as the cause of throughput dips.

**O5 — Limits of inference.** Chapter 7 states them. Above all, these are measurements of an
emulated system inside a virtual machine, sampled at 20 ms on a clock that is not aligned
with the receiver's.

**Future work, within the same scope.** Exercise the `alpha-1.1` cross-check live; export
the attach-time port pair from the instrument; measure sampling cost at L2 and at 0 ms
with an unsampled arm; vary the sampling period relative to the delay to test phase
sensitivity; and record the write path's wait reason in the formal instrument.

### 8.2 Reproduction (summary; details in `docs/tfg_beta/REPRODUCE.md`)

**Replaying the archived analysis** needs no QEMU or network:

1. clone the repository and check out `thesis/alpha`;
2. `python3 bsp/qemu-vexpress-a9/experiment/scripts/analyse_formal.py` regenerates
   `docs/tfg_alpha/results/` from the committed ledger, collector rows and raw attempt
   files; `git diff --stat docs/tfg_alpha/results` should show no change;
3. `phase0_sampler_cost.py` regenerates the historical sampler-cost table, and
   `tests/test_alpha.sh` runs the 34 harness checks on archived fixtures.

**Collecting a new dataset** never writes into the archived one, which is closed:

1. restore the patched `iperf.c` (`experiment/deps/check_deps.sh --reconstruct`), create
   `tap0`, install the `tfg-set-netem` wrapper (manual, privileged);
2. choose a new dataset name and export `FX_DATASET=<name>`; build images with
   `build_formal_images.sh L0 L1 L2 STOCK` (records and images go under the dataset);
3. run two readiness attempts, which must also exercise the `alpha-1.1` cross-check;
4. run `run_formal_campaign.py` with nothing else running on the host;
5. analyse with `analyse_formal.py --dataset <name> --out <dir>`.

A new dataset is new evidence under `alpha-1.1`. It is not a replication of the 114
`alpha-1` attempts unless a later, explicit analysis argues the two are comparable.

---

## References

- [Bellard 2005] F. Bellard. "QEMU, a Fast and Portable Dynamic Translator." USENIX Annual
  Technical Conference, FREENIX Track, Anaheim, CA, April 2005.
  https://www.usenix.org/legacy/events/usenix05/tech/freenix/bellard.html
- [Dunkels 2003] A. Dunkels. "Full TCP/IP for 8-Bit Architectures." Proc. 1st Int. Conf.
  on Mobile Systems, Applications, and Services (MobiSys '03), San Francisco, May 2003.
  https://www.usenix.org/conference/mobisys2003/full-tcpip-8-bit-architectures
- [Hemminger 2005] S. Hemminger. "Network Emulation with NetEm." linux.conf.au, April 2005.
- [RFC 4898] M. Mathis, J. Heffner, R. Raghunarayan. "TCP Extended Statistics MIB."
  RFC 4898, May 2007. https://www.rfc-editor.org/rfc/rfc4898
- [RFC 5681] M. Allman, V. Paxson, E. Blanton. "TCP Congestion Control." RFC 5681,
  September 2009. https://www.rfc-editor.org/rfc/rfc5681
- [RFC 7323] D. Borman, B. Braden, V. Jacobson, R. Scheffenegger. "TCP Extensions for High
  Performance." RFC 7323, September 2014. https://www.rfc-editor.org/rfc/rfc7323
- [RFC 9293] W. Eddy (Ed.). "Transmission Control Protocol (TCP)." RFC 9293, August 2022.
  https://www.rfc-editor.org/rfc/rfc9293
- [RT-Thread] RT-Thread Development Team. RT-Thread RTOS, source and documentation.
  https://github.com/RT-Thread/rt-thread (version 5.3.0 used, `include/rtdef.h`).
- [Semke et al. 1998] J. Semke, J. Mahdavi, M. Mathis. "Automatic TCP Buffer Tuning." ACM
  SIGCOMM Computer Communication Review 28(4):315–323, 1998.
- [Zhang et al. 2002] Y. Zhang, L. Breslau, V. Paxson, S. Shenker. "On the Characteristics
  and Origins of Internet Flow Rates." Proc. ACM SIGCOMM 2002, pp. 309–322.
  https://doi.org/10.1145/633025.633055
- lwIP 2.0.3 source, as vendored in `components/net/lwip/lwip-2.0.3/` (all `file:line`
  citations refer to this tree; `lwipopts.h` is the RT-Thread port's
  `components/net/lwip/port/lwipopts.h`).
- netutils `iperf.c`, upstream commit `b77ba3f80f7ab48f7ec22685d495daa7bbffeb44` plus
  `experiment/deps/netutils-iperf_upstream-b77ba3f_to_formal.patch`.
