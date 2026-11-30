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

*(Drafted in the next writing session; see `docs/tfg_alpha/STATUS.md`.)*

## 4. Experimental method

*(Drafted in the next writing session.)*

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
