/*
 * EXPLORATORY queue-count pilot -- lwIP-side diagnostic hook interface.
 *
 * Owner / rationale / definitions:
 *   bsp/qemu-vexpress-a9/experiment/exploratory/queue-count/protocol.md
 * Implementation (counters, per-sample ring, msh commands):
 *   bsp/qemu-vexpress-a9/applications/qpilot/qpilot_diag.c (its SCons group is
 *   only built when TFG_QPILOT_DIAG is defined)
 *
 * This is NOT part of the formal Phase 1 instrument. Every hook below
 * expands to ((void)0) unless TFG_QPILOT_DIAG is defined to 1, which only
 * the exploratory build wrapper (experiment/exploratory/queue-count/
 * scripts/build_image.sh) does, inside a marked block it adds to
 * rtconfig.h for the duration of one build and then removes.
 *
 * Hook placement rule: in tcp_out.c and api_msg.c every hook is written on
 * an EXISTING source line, never on a new one. LWIP_ASSERT expands (via
 * port/arch/cc.h) to sys_arch_assert(__FILE__, __LINE__), so inserting a
 * line would shift the __LINE__ constants of every later assertion and
 * change the formal object code even with the gate off. With same-line
 * hooks a gate-off build is object-identical to the unmodified source,
 * which the build wrapper verifies (stripped-object comparison).
 *
 * Every hook only (a) compares the pcb pointer against the pilot's single
 * target pcb and (b) increments counters / records small snapshots. No
 * hook prints, allocates, blocks, or changes lwIP state. All hooks run with
 * the lwIP core lock held (tcp_write() and lwip_netconn_do_write[more]()
 * are only reached under LOCK_TCPIP_CORE in this LWIP_TCPIP_CORE_LOCKING=1
 * build), which is also the lock the sampler holds when it reads them.
 */
#ifndef QPILOT_HOOKS_H
#define QPILOT_HOOKS_H

/* pbuf-allocation failure sites inside tcp_write() (tcp_out.c). The line
 * numbers are those of the hook (the failure branch), which are the same
 * in the hooked and the unmodified file because hooks are same-line. */
#define QPD_ALLOC_CONCAT_COPY  0   /* phase 2, tcp_pbuf_prealloc() failed   :508 */
#define QPD_ALLOC_CONCAT_ROM   1   /* phase 2, pbuf_alloc(PBUF_ROM) failed  :530 */
#define QPD_ALLOC_SEG_COPY     2   /* phase 3, tcp_pbuf_prealloc() failed   :574 */
#define QPD_ALLOC_SEG_ROM      3   /* phase 3, data pbuf_alloc(ROM) failed  :591 */
#define QPD_ALLOC_SEG_HDR      4   /* phase 3, header pbuf_alloc failed     :610 */
#define QPD_ALLOC_SITES        5

#if defined(TFG_QPILOT_DIAG) && TFG_QPILOT_DIAG

struct tcp_pcb;

/* Sampler side, used only by applications/instr.c's soft-timer callback.
 * qpd_sample_capture() runs with the core lock HELD and only copies;
 * qpd_sample_accum() runs after UNLOCK and does all arithmetic -- the same
 * two-sided lock discipline instr.c already follows. */
typedef struct
{
    unsigned char pending;     /* a blocking netconn write is outstanding */
    unsigned char reason;      /* why the last attempt left it outstanding */
    unsigned char nodelay;     /* TF_NODELAY set on the target pcb */
    unsigned char pad;
    unsigned int  c_bytewait;  /* cumulative attempts clipped by tcp_sndbuf() */
    unsigned int  c_qfull;     /* cumulative current-queue-full refusals */
    unsigned int  c_qproj;     /* cumulative projected-queue refusals */
    unsigned int  c_alloc;     /* cumulative pbuf-alloc + segment-create refusals */
    unsigned int  c_commit;    /* cumulative accepted tcp_write() calls, len > 0 */
    unsigned int  c_pbuf;      /* cumulative pbufs added by those calls */
} qpd_sample_t;

void qpd_set_target(const struct tcp_pcb *pcb);
void qpd_reset(const char *run_id);
void qpd_sample_capture(qpd_sample_t *s, const struct tcp_pcb *pcb);
void qpd_sample_accum(const qpd_sample_t *s, unsigned snd_buf, unsigned queuelen,
                      unsigned tick, unsigned n);

/* QPD_SAMPLE_LOCALS is a declaration, used without a trailing semicolon. */
#define QPD_SAMPLE_LOCALS                 qpd_sample_t l_qpd;
#define QPD_SAMPLE_CAPTURE(pcb)           qpd_sample_capture(&l_qpd, (pcb))
#define QPD_SAMPLE_ACCUM(sb, ql, tick, n) qpd_sample_accum(&l_qpd, (sb), (ql), (tick), (n))
#define QPD_SET_TARGET(pcb)               qpd_set_target(pcb)
#define QPD_RESET(run_id)                 qpd_reset(run_id)

void qpd_tw_state(const struct tcp_pcb *pcb);
void qpd_tw_bytes(const struct tcp_pcb *pcb, unsigned len);
void qpd_tw_qfull(const struct tcp_pcb *pcb, unsigned len);
void qpd_tw_qproj(const struct tcp_pcb *pcb, unsigned len, unsigned projected);
void qpd_tw_alloc(const struct tcp_pcb *pcb, int site);
void qpd_tw_segfail(const struct tcp_pcb *pcb);
void qpd_cs_memp(const struct tcp_pcb *pcb);
void qpd_cs_hdr(const struct tcp_pcb *pcb);
void qpd_tw_commit(const struct tcp_pcb *pcb, unsigned len, unsigned queuelen_after);
void qpd_write_begin(const struct tcp_pcb *pcb, unsigned long len);
void qpd_wm_attempt(const struct tcp_pcb *pcb, unsigned len, unsigned available);
void qpd_wm_tcpwrite(const struct tcp_pcb *pcb, unsigned len, int err);
void qpd_wm_done(const struct tcp_pcb *pcb, int finished);

/* tcp_out.c: tcp_write_checks() */
#define QPD_TW_STATE(pcb)               qpd_tw_state(pcb)
#define QPD_TW_BYTES(pcb, len)          qpd_tw_bytes((pcb), (len))
#define QPD_TW_QFULL(pcb, len)          qpd_tw_qfull((pcb), (len))
/* tcp_out.c: tcp_write() */
#define QPD_TW_QPROJ(pcb, len, proj)    qpd_tw_qproj((pcb), (len), (proj))
#define QPD_TW_ALLOC(pcb, site)         qpd_tw_alloc((pcb), (site))
#define QPD_TW_SEGFAIL(pcb)             qpd_tw_segfail(pcb)
#define QPD_TW_COMMIT(pcb, len, qafter) qpd_tw_commit((pcb), (len), (qafter))
/* tcp_out.c: tcp_create_segment() (any caller) */
#define QPD_CS_MEMP(pcb)                qpd_cs_memp(pcb)
#define QPD_CS_HDR(pcb)                 qpd_cs_hdr(pcb)
/* api_msg.c: lwip_netconn_do_write() / lwip_netconn_do_writemore() */
#define QPD_WRITE_BEGIN(pcb, len)       qpd_write_begin((pcb), (len))
#define QPD_WM_ATTEMPT(pcb, len, avail) qpd_wm_attempt((pcb), (len), (avail))
#define QPD_WM_TCPWRITE(pcb, len, err)  qpd_wm_tcpwrite((pcb), (len), (err))
#define QPD_WM_DONE(pcb, finished)      qpd_wm_done((pcb), (finished))

#else /* gate off: formal builds */

#define QPD_SAMPLE_LOCALS
#define QPD_SAMPLE_CAPTURE(pcb)           ((void)0)
#define QPD_SAMPLE_ACCUM(sb, ql, tick, n) ((void)0)
#define QPD_SET_TARGET(pcb)               ((void)0)
#define QPD_RESET(run_id)                 ((void)0)

#define QPD_TW_STATE(pcb)               ((void)0)
#define QPD_TW_BYTES(pcb, len)          ((void)0)
#define QPD_TW_QFULL(pcb, len)          ((void)0)
#define QPD_TW_QPROJ(pcb, len, proj)    ((void)0)
#define QPD_TW_ALLOC(pcb, site)         ((void)0)
#define QPD_TW_SEGFAIL(pcb)             ((void)0)
#define QPD_TW_COMMIT(pcb, len, qafter) ((void)0)
#define QPD_CS_MEMP(pcb)                ((void)0)
#define QPD_CS_HDR(pcb)                 ((void)0)
#define QPD_WRITE_BEGIN(pcb, len)       ((void)0)
#define QPD_WM_ATTEMPT(pcb, len, avail) ((void)0)
#define QPD_WM_TCPWRITE(pcb, len, err)  ((void)0)
#define QPD_WM_DONE(pcb, finished)      ((void)0)

#endif /* TFG_QPILOT_DIAG */

#endif /* QPILOT_HOOKS_H */
