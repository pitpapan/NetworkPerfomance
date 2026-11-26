/*
 * EXPLORATORY queue-count pilot -- application-facing interface.
 * See experiment/exploratory/queue-count/protocol.md. Not part of the
 * formal Phase 1 instrument; only meaningful when TFG_QPILOT_DIAG == 1.
 */
#ifndef __QPILOT_DIAG_H__
#define __QPILOT_DIAG_H__

#include <rtconfig.h>

#if defined(TFG_QPILOT_DIAG) && TFG_QPILOT_DIAG

#ifndef TFG_QPILOT_WRITE_BYTES
#error "TFG_QPILOT_DIAG=1 requires TFG_QPILOT_WRITE_BYTES (set by the pilot build wrapper)"
#endif

/* Called by iperf.c with the return value of its own
 * setsockopt(IPPROTO_TCP, TCP_NODELAY, 1) call, right after it is made.
 * Records it for qdiag_dump and prints one line; not on any TCP path. */
void qpd_note_nodelay(int setsockopt_ret);

#endif /* TFG_QPILOT_DIAG */

#endif /* __QPILOT_DIAG_H__ */
