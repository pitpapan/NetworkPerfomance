/*
 * EXPLORATORY queue-count pilot diagnostics -- implementation.
 *
 * Protocol, definitions, predictions and limitations:
 *   experiment/exploratory/queue-count/protocol.md
 * lwIP-side hook interface (and the same-line placement rule):
 *   components/net/lwip/port/qpilot_hooks.h
 *
 * NOT part of the formal Phase 1 instrument. This directory's SCons group
 * (applications/qpilot/SConscript) is only built when rtconfig.h defines
 * TFG_QPILOT_DIAG, which only the exploratory build wrapper does, so formal
 * builds neither compile nor link it. Formal mech_* metrics (instr.c) are
 * not touched: everything here is reported separately (qdiag_dump /
 * qdiag_trace) under the same run_id that instr_reset stores.
 *
 * What it distinguishes, for the single connection instr.c is attached to:
 *   1. a blocking write waiting with no / too little byte space
 *      (lwip_netconn_do_writemore() clipped len to tcp_sndbuf(); this never
 *      reaches tcp_write() as ERR_MEM -- a zero-length tcp_write() returns
 *      ERR_OK -- so it is counted at the do_writemore level);
 *   2. tcp_write() refused because the current queue is full
 *      (tcp_write_checks(): snd_queuelen >= TCP_SND_QUEUELEN);
 *   3. tcp_write() refused because the queue AFTER this write would exceed
 *      the limit although the current queue is below it (phase 3:
 *      queuelen > TCP_SND_QUEUELEN; tcp_write_checks() already passed, so
 *      current occupancy < limit by construction);
 *   4. pbuf-allocation failures (5 sites) and segment-creation failures
 *      (tcp_create_segment(): memp TCP_SEG pool empty, or no header room);
 *   5. no pending write / unknown or inconsistent reason.
 *
 * Lifetime of the sampled "reason": it is set by the do_writemore attempt
 * that leaves a blocking write outstanding and is overwritten by the next
 * attempt on that write (every ACK that frees space runs sent_tcp ->
 * do_writemore inside the same core-locked section). Progress clears it
 * (an accepted tcp_write() with len > 0 resets it to NONE before the
 * attempt decides whether the write is still outstanding); completion
 * clears it and the pending flag. It is only reported while pending == 1,
 * and the sampler cross-checks it against live pcb state (a BYTES reason
 * with live snd_buf > 0 is classified UNKNOWN, not BYTES).
 */
#include <rtthread.h>
#include <string.h>
#include <stdlib.h>

#include "qpilot_diag.h"

#if defined(TFG_QPILOT_DIAG) && TFG_QPILOT_DIAG

#include "lwip/opt.h"
#include "lwip/err.h"
#include "lwip/tcp.h"
#include "lwip/tcpip.h"

#ifndef TFG_QPILOT_IMAGE
#define TFG_QPILOT_IMAGE "unset"
#endif

#ifdef INSTR_APP_WRITE_BYTES
#define QPD_INSTR_APP_WRITE_BYTES ((int)INSTR_APP_WRITE_BYTES)
#else
#define QPD_INSTR_APP_WRITE_BYTES (-1)
#endif

#define QPD_RUN_ID_MAX  32
#define QPD_RING_SLOTS  8192u   /* == instr.c INSTR_TRACE_SLOTS; rows join on n */

/* Reason the last attempt left a blocking write outstanding. */
#define QPD_R_NONE   0
#define QPD_R_BYTES  1
#define QPD_R_QFULL  2
#define QPD_R_QPROJ  3
#define QPD_R_ALLOC  4
#define QPD_R_OTHER  5

/* Per-sample class: mutually exclusive and exhaustive (sum == s_count). */
#define QPD_C_NO_PENDING    0
#define QPD_C_PEND_BYTES    1
#define QPD_C_PEND_QFULL    2
#define QPD_C_PEND_QPROJ    3
#define QPD_C_PEND_ALLOC    4
#define QPD_C_PEND_UNKNOWN  5
#define QPD_CLASSES         6

/* Written only by the hooks, with the core lock held. */
typedef struct
{
    char         run_id[QPD_RUN_ID_MAX];

    rt_uint32_t  wr_count, wr_len_min, wr_len_max, wr_bytes;

    rt_uint32_t  wm_attempts, wm_avail_zero, wm_avail_partial;
    rt_uint32_t  wm_progress, wm_zero_len_ok, wm_errmem, wm_err_other;
    rt_uint32_t  wm_finished, wm_left_pending;

    rt_uint32_t  tw_commit, tw_commit_zero_len, tw_commit_bytes, tw_pbuf_added;
    rt_uint32_t  tw_pbuf_hist[6];          /* pbufs added per accepted write: 0..4, >=5 */
    rt_uint32_t  tw_state, tw_bytes, tw_qfull, tw_qproj, tw_segfail;
    rt_uint32_t  tw_alloc[QPD_ALLOC_SITES];
    rt_uint32_t  cs_memp, cs_hdr;

    /* "most recent event of this kind" snapshots, with their own tick */
    rt_uint32_t  lq_full_tick, lq_full_queuelen, lq_full_snd_buf, lq_full_len;
    rt_uint32_t  lq_proj_tick, lq_proj_cur, lq_proj_proj, lq_proj_snd_buf, lq_proj_len;

    rt_int32_t   nodelay_ret;              /* -999 = never noted */
    rt_uint32_t  nodelay_noted;

    rt_uint8_t   pending, reason, attempt_site, attempt_clipped;
} qpd_core_t;

/* Written only by the soft-timer thread, after UNLOCK_TCPIP_CORE(). */
typedef struct
{
    rt_uint32_t  count;
    rt_uint32_t  cls[QPD_CLASSES];
    rt_uint32_t  pendq_space;      /* QFULL/QPROJ samples with live snd_buf >= one write */
    rt_uint32_t  qfull_live_full;  /* QFULL samples whose live queuelen >= TCP_SND_QUEUELEN */
    rt_uint32_t  nodelay_set;      /* samples with TF_NODELAY set on the pcb */
    rt_uint32_t  ring_misalign;    /* samples whose index != instr trace index */
    qpd_sample_t prev;             /* cumulative snapshot at the previous sample */
} qpd_samp_t;

typedef struct
{
    rt_uint32_t  tick;
    rt_uint8_t   cls;
    rt_uint8_t   flags;            /* bit0 TF_NODELAY, bit1 pending */
    rt_uint16_t  d_bytewait, d_qfull, d_qproj, d_alloc, d_commit, d_pbuf;
} qpd_slot_t;

static const struct tcp_pcb *g_qpd_target = RT_NULL;   /* core lock */
static qpd_core_t            g_qc;
static qpd_samp_t            g_qs;
static qpd_slot_t            g_qpd_ring[QPD_RING_SLOTS];

#define QPD_IS_TARGET(pcb) ((pcb) != RT_NULL && (const struct tcp_pcb *)(pcb) == g_qpd_target)

/* ---------------------------------------------------------------------
 * Reset / target. Reset follows instr_accum_reset()'s contract: call it
 * while no connection is attached (hooks then ignore every pcb, and the
 * sampler timer is stopped), so no lock is needed.
 * ------------------------------------------------------------------- */
void qpd_reset(const char *run_id)
{
    rt_memset(&g_qc, 0, sizeof(g_qc));
    rt_memset(&g_qs, 0, sizeof(g_qs));
    if (run_id != RT_NULL)
    {
        rt_strncpy(g_qc.run_id, run_id, QPD_RUN_ID_MAX - 1);
    }
    g_qc.wr_len_min  = 0xFFFFFFFFu;
    g_qc.nodelay_ret = -999;
}

/* Core lock held (instr_attach/instr_detach). */
void qpd_set_target(const struct tcp_pcb *pcb)
{
    g_qpd_target       = pcb;
    g_qc.pending       = 0;
    g_qc.reason        = QPD_R_NONE;
    g_qc.attempt_site  = QPD_R_NONE;
}

/* ---------------------------------------------------------------------
 * lwIP hooks (core lock held, target pcb only, no printing).
 * ------------------------------------------------------------------- */
void qpd_tw_state(const struct tcp_pcb *pcb)
{
    if (!QPD_IS_TARGET(pcb)) { return; }
    g_qc.tw_state++;
    g_qc.attempt_site = QPD_R_OTHER;
}

void qpd_tw_bytes(const struct tcp_pcb *pcb, unsigned len)
{
    (void)len;
    if (!QPD_IS_TARGET(pcb)) { return; }
    g_qc.tw_bytes++;
    g_qc.attempt_site = QPD_R_BYTES;
}

void qpd_tw_qfull(const struct tcp_pcb *pcb, unsigned len)
{
    if (!QPD_IS_TARGET(pcb)) { return; }
    g_qc.tw_qfull++;
    g_qc.attempt_site     = QPD_R_QFULL;
    g_qc.lq_full_tick     = (rt_uint32_t)rt_tick_get();
    g_qc.lq_full_queuelen = pcb->snd_queuelen;
    g_qc.lq_full_snd_buf  = pcb->snd_buf;
    g_qc.lq_full_len      = len;
}

void qpd_tw_qproj(const struct tcp_pcb *pcb, unsigned len, unsigned projected)
{
    if (!QPD_IS_TARGET(pcb)) { return; }
    g_qc.tw_qproj++;
    g_qc.attempt_site    = QPD_R_QPROJ;
    g_qc.lq_proj_tick    = (rt_uint32_t)rt_tick_get();
    g_qc.lq_proj_cur     = pcb->snd_queuelen;
    g_qc.lq_proj_proj    = projected;
    g_qc.lq_proj_snd_buf = pcb->snd_buf;
    g_qc.lq_proj_len     = len;
}

void qpd_tw_alloc(const struct tcp_pcb *pcb, int site)
{
    if (!QPD_IS_TARGET(pcb)) { return; }
    if (site >= 0 && site < QPD_ALLOC_SITES) { g_qc.tw_alloc[site]++; }
    g_qc.attempt_site = QPD_R_ALLOC;
}

void qpd_tw_segfail(const struct tcp_pcb *pcb)
{
    if (!QPD_IS_TARGET(pcb)) { return; }
    g_qc.tw_segfail++;
    g_qc.attempt_site = QPD_R_ALLOC;
}

void qpd_cs_memp(const struct tcp_pcb *pcb)
{
    if (!QPD_IS_TARGET(pcb)) { return; }
    g_qc.cs_memp++;
}

void qpd_cs_hdr(const struct tcp_pcb *pcb)
{
    if (!QPD_IS_TARGET(pcb)) { return; }
    g_qc.cs_hdr++;
}

/* Called just before tcp_write() commits pcb->snd_queuelen = queuelen, so
 * pcb->snd_queuelen still holds the pre-write value. */
void qpd_tw_commit(const struct tcp_pcb *pcb, unsigned len, unsigned queuelen_after)
{
    rt_uint32_t added;

    if (!QPD_IS_TARGET(pcb)) { return; }
    if (len == 0)
    {
        g_qc.tw_commit_zero_len++;
        return;
    }
    added = (queuelen_after >= pcb->snd_queuelen) ? (queuelen_after - pcb->snd_queuelen) : 0u;
    g_qc.tw_commit++;
    g_qc.tw_commit_bytes += len;
    g_qc.tw_pbuf_added   += added;
    g_qc.tw_pbuf_hist[(added > 5u) ? 5u : added]++;
}

void qpd_write_begin(const struct tcp_pcb *pcb, unsigned long len)
{
    rt_uint32_t l;

    if (!QPD_IS_TARGET(pcb)) { return; }
    l = (len > 0xFFFFFFFFul) ? 0xFFFFFFFFu : (rt_uint32_t)len;
    g_qc.wr_count++;
    g_qc.wr_bytes += l;
    if (l < g_qc.wr_len_min) { g_qc.wr_len_min = l; }
    if (l > g_qc.wr_len_max) { g_qc.wr_len_max = l; }
}

void qpd_wm_attempt(const struct tcp_pcb *pcb, unsigned len, unsigned available)
{
    if (!QPD_IS_TARGET(pcb)) { return; }
    g_qc.wm_attempts++;
    g_qc.attempt_site    = QPD_R_NONE;
    g_qc.attempt_clipped = 0;
    if (available < len)
    {
        g_qc.attempt_clipped = 1;
        if (available == 0) { g_qc.wm_avail_zero++;    }
        else                { g_qc.wm_avail_partial++; }
    }
}

void qpd_wm_tcpwrite(const struct tcp_pcb *pcb, unsigned len, int err)
{
    if (!QPD_IS_TARGET(pcb)) { return; }
    if (err == ERR_OK)
    {
        if (len > 0)
        {
            g_qc.wm_progress++;
            g_qc.reason = QPD_R_NONE;      /* progress expires any earlier reason */
        }
        else
        {
            g_qc.wm_zero_len_ok++;         /* clipped to 0 bytes: tcp_write() saw len 0 */
            g_qc.reason = QPD_R_BYTES;
        }
    }
    else if (err == ERR_MEM)
    {
        g_qc.wm_errmem++;
        g_qc.reason = (g_qc.attempt_site != QPD_R_NONE) ? g_qc.attempt_site : QPD_R_OTHER;
    }
    else
    {
        g_qc.wm_err_other++;
        g_qc.reason = QPD_R_OTHER;
    }
}

void qpd_wm_done(const struct tcp_pcb *pcb, int finished)
{
    if (!QPD_IS_TARGET(pcb)) { return; }
    if (finished)
    {
        g_qc.wm_finished++;
        g_qc.pending = 0;
        g_qc.reason  = QPD_R_NONE;
    }
    else
    {
        g_qc.wm_left_pending++;
        g_qc.pending = 1;
        if (g_qc.reason == QPD_R_NONE)
        {
            /* accepted bytes but the write is still outstanding: only a
             * tcp_sndbuf() clip can cause that in this blocking path */
            g_qc.reason = g_qc.attempt_clipped ? QPD_R_BYTES : QPD_R_OTHER;
        }
    }
}

/* ---------------------------------------------------------------------
 * Sampler side.
 * ------------------------------------------------------------------- */
/* Core lock HELD: copy only. */
void qpd_sample_capture(qpd_sample_t *s, const struct tcp_pcb *pcb)
{
    rt_uint32_t alloc = g_qc.tw_segfail;
    int i;

    for (i = 0; i < QPD_ALLOC_SITES; i++) { alloc += g_qc.tw_alloc[i]; }

    s->pending    = g_qc.pending;
    s->reason     = g_qc.reason;
    s->nodelay    = (pcb != RT_NULL && (pcb->flags & TF_NODELAY)) ? 1 : 0;
    s->pad        = 0;
    s->c_bytewait = g_qc.wm_avail_zero + g_qc.wm_avail_partial;
    s->c_qfull    = g_qc.tw_qfull;
    s->c_qproj    = g_qc.tw_qproj;
    s->c_alloc    = alloc;
    s->c_commit   = g_qc.tw_commit;
    s->c_pbuf     = g_qc.tw_pbuf_added;
}

static rt_uint16_t qpd_sat16(rt_uint32_t now, rt_uint32_t before)
{
    rt_uint32_t d = now - before;
    return (d > 0xFFFFu) ? 0xFFFFu : (rt_uint16_t)d;
}

/* Core lock NOT held: all arithmetic. */
void qpd_sample_accum(const qpd_sample_t *s, unsigned snd_buf, unsigned queuelen,
                      unsigned tick, unsigned n)
{
    rt_uint8_t cls;
    qpd_slot_t *slot;

    if (!s->pending)
    {
        cls = QPD_C_NO_PENDING;
    }
    else
    {
        switch (s->reason)
        {
        case QPD_R_BYTES: cls = (snd_buf == 0) ? QPD_C_PEND_BYTES : QPD_C_PEND_UNKNOWN; break;
        case QPD_R_QFULL: cls = QPD_C_PEND_QFULL; break;
        case QPD_R_QPROJ: cls = QPD_C_PEND_QPROJ; break;
        case QPD_R_ALLOC: cls = QPD_C_PEND_ALLOC; break;
        default:          cls = QPD_C_PEND_UNKNOWN; break;
        }
    }

    if (n != g_qs.count) { g_qs.ring_misalign++; }
    g_qs.count++;
    g_qs.cls[cls]++;
    if ((cls == QPD_C_PEND_QFULL || cls == QPD_C_PEND_QPROJ) &&
        snd_buf >= (unsigned)TFG_QPILOT_WRITE_BYTES)
    {
        g_qs.pendq_space++;
    }
    if (cls == QPD_C_PEND_QFULL && queuelen >= (unsigned)TCP_SND_QUEUELEN)
    {
        g_qs.qfull_live_full++;
    }
    if (s->nodelay) { g_qs.nodelay_set++; }

    slot = &g_qpd_ring[n % QPD_RING_SLOTS];
    slot->tick       = tick;
    slot->cls        = cls;
    slot->flags      = (rt_uint8_t)((s->nodelay ? 1u : 0u) | (s->pending ? 2u : 0u));
    slot->d_bytewait = qpd_sat16(s->c_bytewait, g_qs.prev.c_bytewait);
    slot->d_qfull    = qpd_sat16(s->c_qfull,    g_qs.prev.c_qfull);
    slot->d_qproj    = qpd_sat16(s->c_qproj,    g_qs.prev.c_qproj);
    slot->d_alloc    = qpd_sat16(s->c_alloc,    g_qs.prev.c_alloc);
    slot->d_commit   = qpd_sat16(s->c_commit,   g_qs.prev.c_commit);
    slot->d_pbuf     = qpd_sat16(s->c_pbuf,     g_qs.prev.c_pbuf);
    g_qs.prev = *s;
}

/* iperf thread, right after its setsockopt(TCP_NODELAY). Not a TCP path. */
void qpd_note_nodelay(int setsockopt_ret)
{
    g_qc.nodelay_ret = setsockopt_ret;
    g_qc.nodelay_noted++;
    rt_kprintf("qpilot: setsockopt(IPPROTO_TCP,TCP_NODELAY,1) ret=%d write_bytes=%d\n",
               setsockopt_ret, (int)TFG_QPILOT_WRITE_BYTES);
}

/* ---------------------------------------------------------------------
 * Output. msh thread; each rt_kprintf stays well under RT_CONSOLEBUF_SIZE.
 * ------------------------------------------------------------------- */
static void qpd_print_cfg(void)
{
    rt_kprintf("QPILOT_CFG image=%s diag=1 write_bytes=%d instr_app_write_bytes=%d "
               "TCP_SND_BUF=%d TCP_SND_QUEUELEN=%d MEMP_NUM_TCP_SEG=%d TCP_MSS=%d "
               "TCP_WND=%d nodelay_requested=1 ring_slots=%u\n",
               TFG_QPILOT_IMAGE, (int)TFG_QPILOT_WRITE_BYTES, QPD_INSTR_APP_WRITE_BYTES,
               (int)TCP_SND_BUF, (int)TCP_SND_QUEUELEN, (int)MEMP_NUM_TCP_SEG,
               (int)TCP_MSS, (int)TCP_WND, (rt_uint32_t)QPD_RING_SLOTS);
}

static int qpd_banner(void)
{
    rt_kprintf("QPILOT_WARNING exploratory queue-count diagnostic firmware; not a formal Phase 1 image\n");
    qpd_print_cfg();
    return 0;
}
INIT_APP_EXPORT(qpd_banner);

static void qpd_print_dump(void)
{
    const qpd_core_t *c = &g_qc;
    const qpd_samp_t *s = &g_qs;

    rt_kprintf("QPD_DUMP {\"run_id\":\"%s\",\"qpd_version\":1,\"image\":\"%s\",\"write_bytes\":%d,"
               "\"tcp_snd_queuelen\":%d,\"memp_num_tcp_seg\":%d,\"tcp_snd_buf\":%d,",
               c->run_id, TFG_QPILOT_IMAGE, (int)TFG_QPILOT_WRITE_BYTES,
               (int)TCP_SND_QUEUELEN, (int)MEMP_NUM_TCP_SEG, (int)TCP_SND_BUF);
    rt_kprintf("\"nodelay_setsockopt_ret\":%d,\"nodelay_noted\":%u,\"wr_count\":%u,"
               "\"wr_len_min\":%u,\"wr_len_max\":%u,\"wr_bytes\":%u,",
               (int)c->nodelay_ret, c->nodelay_noted, c->wr_count,
               c->wr_count ? c->wr_len_min : 0u, c->wr_len_max, c->wr_bytes);
    rt_kprintf("\"wm_attempts\":%u,\"wm_avail_zero\":%u,\"wm_avail_partial\":%u,"
               "\"wm_progress\":%u,\"wm_zero_len_ok\":%u,",
               c->wm_attempts, c->wm_avail_zero, c->wm_avail_partial,
               c->wm_progress, c->wm_zero_len_ok);
    rt_kprintf("\"wm_errmem\":%u,\"wm_err_other\":%u,\"wm_finished\":%u,\"wm_left_pending\":%u,",
               c->wm_errmem, c->wm_err_other, c->wm_finished, c->wm_left_pending);
    rt_kprintf("\"tw_commit\":%u,\"tw_commit_zero_len\":%u,\"tw_commit_bytes\":%u,"
               "\"tw_pbuf_added\":%u,\"tw_pbuf_hist\":[%u,%u,%u,%u,%u,%u],",
               c->tw_commit, c->tw_commit_zero_len, c->tw_commit_bytes, c->tw_pbuf_added,
               c->tw_pbuf_hist[0], c->tw_pbuf_hist[1], c->tw_pbuf_hist[2],
               c->tw_pbuf_hist[3], c->tw_pbuf_hist[4], c->tw_pbuf_hist[5]);
    rt_kprintf("\"tw_state@tcp_out.c:315\":%u,\"tw_bytes@tcp_out.c:324\":%u,"
               "\"tw_qfull@tcp_out.c:336\":%u,\"tw_qproj@tcp_out.c:625\":%u,",
               c->tw_state, c->tw_bytes, c->tw_qfull, c->tw_qproj);
    rt_kprintf("\"tw_segfail@tcp_out.c:629\":%u,\"cs_memp_seg@tcp_out.c:180\":%u,"
               "\"cs_hdr@tcp_out.c:202\":%u,",
               c->tw_segfail, c->cs_memp, c->cs_hdr);
    rt_kprintf("\"alloc_concat_copy@tcp_out.c:508\":%u,\"alloc_concat_rom@tcp_out.c:530\":%u,"
               "\"alloc_seg_copy@tcp_out.c:574\":%u,",
               c->tw_alloc[QPD_ALLOC_CONCAT_COPY], c->tw_alloc[QPD_ALLOC_CONCAT_ROM],
               c->tw_alloc[QPD_ALLOC_SEG_COPY]);
    rt_kprintf("\"alloc_seg_rom@tcp_out.c:591\":%u,\"alloc_seg_hdr@tcp_out.c:610\":%u,",
               c->tw_alloc[QPD_ALLOC_SEG_ROM], c->tw_alloc[QPD_ALLOC_SEG_HDR]);
    rt_kprintf("\"last_qfull_tick\":%u,\"last_qfull_queuelen\":%u,\"last_qfull_snd_buf\":%u,"
               "\"last_qfull_len\":%u,",
               c->lq_full_tick, c->lq_full_queuelen, c->lq_full_snd_buf, c->lq_full_len);
    rt_kprintf("\"last_qproj_tick\":%u,\"last_qproj_cur\":%u,\"last_qproj_proj\":%u,"
               "\"last_qproj_snd_buf\":%u,\"last_qproj_len\":%u,",
               c->lq_proj_tick, c->lq_proj_cur, c->lq_proj_proj,
               c->lq_proj_snd_buf, c->lq_proj_len);
    rt_kprintf("\"s_count\":%u,\"s_no_pending\":%u,\"s_pend_bytes\":%u,\"s_pend_qfull\":%u,"
               "\"s_pend_qproj\":%u,\"s_pend_alloc\":%u,",
               s->count, s->cls[QPD_C_NO_PENDING], s->cls[QPD_C_PEND_BYTES],
               s->cls[QPD_C_PEND_QFULL], s->cls[QPD_C_PEND_QPROJ], s->cls[QPD_C_PEND_ALLOC]);
    rt_kprintf("\"s_pend_unknown\":%u,\"s_pendq_space\":%u,\"s_qfull_live_full\":%u,"
               "\"s_nodelay_set\":%u,\"s_ring_misalign\":%u,\"ring_slots\":%u}\n",
               s->cls[QPD_C_PEND_UNKNOWN], s->pendq_space, s->qfull_live_full,
               s->nodelay_set, s->ring_misalign, (rt_uint32_t)QPD_RING_SLOTS);
}

static int qdiag_dump(int argc, char **argv)
{
    (void)argc; (void)argv;
    qpd_print_dump();
    return 0;
}

static int qdiag_cfg(int argc, char **argv)
{
    (void)argc; (void)argv;
    qpd_print_cfg();
    return 0;
}

/* Per-sample diagnostic series, oldest retained first; row n joins the
 * instr_trace row with the same n (and the same tick). */
static int qdiag_trace(int argc, char **argv)
{
    rt_uint32_t stride = 1, total, start, i;

    if (argc >= 2)
    {
        stride = (rt_uint32_t)atoi(argv[1]);
        if (stride == 0) { stride = 1; }
    }
    total = g_qs.count;
    start = (total > QPD_RING_SLOTS) ? (total - QPD_RING_SLOTS) : 0u;

    rt_kprintf("QPD_TRACE_BEGIN run_id=%s written=%u retained_from=%u stride=%u\n",
               g_qc.run_id, total, start, stride);
    rt_kprintf("n,tick,cls,flags,d_bytewait,d_qfull,d_qproj,d_alloc,d_commit,d_pbuf\n");
    for (i = start; i < total; i += stride)
    {
        const qpd_slot_t *t = &g_qpd_ring[i % QPD_RING_SLOTS];
        rt_kprintf("%u,%u,%u,%u,%u,%u,%u,%u,%u,%u\n", i, t->tick,
                   (rt_uint32_t)t->cls, (rt_uint32_t)t->flags,
                   (rt_uint32_t)t->d_bytewait, (rt_uint32_t)t->d_qfull,
                   (rt_uint32_t)t->d_qproj, (rt_uint32_t)t->d_alloc,
                   (rt_uint32_t)t->d_commit, (rt_uint32_t)t->d_pbuf);
    }
    rt_kprintf("QPD_TRACE_END run_id=%s\n", g_qc.run_id);
    return 0;
}

/* ---------------------------------------------------------------------
 * Synthetic self-test. Drives every hook through a scripted sequence on a
 * fake pcb (and on a second, non-target fake pcb that must be ignored),
 * checks every counter, sample class and per-sample delta against the
 * expected values, prints a dump for host-side cross-checking, then resets
 * and checks that everything is zero. Refuses to run while a real
 * connection is attached. Leaves the diagnostic state reset; instr_reset
 * <run_id> resets it again before a real attempt.
 * ------------------------------------------------------------------- */
static struct tcp_pcb s_fake_a, s_fake_b;
static int s_st_checks, s_st_failed;

static void qpd_st_chk(const char *name, rt_uint32_t got, rt_uint32_t want)
{
    s_st_checks++;
    if (got != want) { s_st_failed++; }
    rt_kprintf("QPD_SELFTEST %s got=%u want=%u %s\n", name, got, want,
               (got == want) ? "OK" : "FAIL");
}

/* One sample: capture under the lock exactly as the timer does, then
 * accumulate after unlocking. */
static void qpd_st_sample(rt_uint32_t snd_buf, rt_uint32_t queuelen, rt_uint32_t n)
{
    qpd_sample_t s;
    LOCK_TCPIP_CORE();
    qpd_sample_capture(&s, &s_fake_a);
    UNLOCK_TCPIP_CORE();
    qpd_sample_accum(&s, snd_buf, queuelen, 1000u + 2u * n, n);
}

static int qdiag_selftest(int argc, char **argv)
{
    const struct tcp_pcb *a = &s_fake_a, *b = &s_fake_b;
    const rt_uint32_t Q = (rt_uint32_t)TCP_SND_QUEUELEN;
    const rt_uint32_t BIG = 32000u;  /* >= any pilot write size, < TCP_SND_BUF */
    int attached, i;
    rt_uint32_t sum;

    (void)argc; (void)argv;

    LOCK_TCPIP_CORE();
    attached = (g_qpd_target != RT_NULL);
    UNLOCK_TCPIP_CORE();
    if (attached)
    {
        rt_kprintf("QPD_SELFTEST_RESULT REFUSED (a connection is attached)\n");
        return -1;
    }

    s_st_checks = 0; s_st_failed = 0;
    rt_memset(&s_fake_a, 0, sizeof(s_fake_a));
    rt_memset(&s_fake_b, 0, sizeof(s_fake_b));
    s_fake_a.flags = TF_NODELAY;

    qpd_reset("qpd_selftest");
    LOCK_TCPIP_CORE();
    qpd_set_target(a);

    /* step 1: write clipped to 0 bytes -> tcp_write(len 0) == ERR_OK -> pending BYTES */
    qpd_write_begin(a, 32);
    s_fake_a.snd_queuelen = 10; s_fake_a.snd_buf = 0;
    qpd_wm_attempt(a, 32, 0);
    qpd_tw_commit(a, 0, 10);
    qpd_wm_tcpwrite(a, 0, ERR_OK);
    qpd_wm_done(a, 0);
    UNLOCK_TCPIP_CORE();
    qpd_st_sample(0, 10, 0);                       /* -> PEND_BYTES, d_bytewait 1 */

    /* step 2: current queue full while byte space remains -> pending QFULL */
    LOCK_TCPIP_CORE();
    s_fake_a.snd_queuelen = (u16_t)Q; s_fake_a.snd_buf = (tcpwnd_size_t)BIG;
    qpd_wm_attempt(a, 32, BIG);
    qpd_tw_qfull(a, 32);
    qpd_wm_tcpwrite(a, 32, ERR_MEM);
    qpd_wm_done(a, 0);
    UNLOCK_TCPIP_CORE();
    qpd_st_sample(BIG, Q, 1);                      /* -> PEND_QFULL, space, live full */

    /* step 3: progress completes the write -> reason and pending cleared */
    LOCK_TCPIP_CORE();
    s_fake_a.snd_queuelen = 10;
    qpd_wm_attempt(a, 32, BIG);
    qpd_tw_commit(a, 32, 11);                      /* +1 pbuf */
    qpd_wm_tcpwrite(a, 32, ERR_OK);
    qpd_wm_done(a, 1);
    UNLOCK_TCPIP_CORE();
    qpd_st_sample(BIG, 11, 2);                     /* -> NO_PENDING, d_commit 1, d_pbuf 1 */

    /* step 4: projected queue would exceed the limit although current < limit */
    LOCK_TCPIP_CORE();
    s_fake_a.snd_queuelen = (u16_t)(Q - 1);
    qpd_wm_attempt(a, 4096, BIG);
    qpd_tw_qproj(a, 4096, Q + 1);
    qpd_wm_tcpwrite(a, 4096, ERR_MEM);
    qpd_wm_done(a, 0);
    UNLOCK_TCPIP_CORE();
    qpd_st_sample(BIG, Q - 1, 3);                  /* -> PEND_QPROJ, space */

    /* step 5: pbuf allocation failure */
    LOCK_TCPIP_CORE();
    qpd_wm_attempt(a, 32, BIG);
    qpd_tw_alloc(a, QPD_ALLOC_SEG_COPY);
    qpd_wm_tcpwrite(a, 32, ERR_MEM);
    qpd_wm_done(a, 0);
    UNLOCK_TCPIP_CORE();
    qpd_st_sample(BIG, 20, 4);                     /* -> PEND_ALLOC, d_alloc 1 */

    /* step 6: segment pool empty inside tcp_create_segment() */
    LOCK_TCPIP_CORE();
    qpd_wm_attempt(a, 32, BIG);
    qpd_cs_memp(a);
    qpd_tw_segfail(a);
    qpd_wm_tcpwrite(a, 32, ERR_MEM);
    qpd_wm_done(a, 0);
    UNLOCK_TCPIP_CORE();
    qpd_st_sample(BIG, 20, 5);                     /* -> PEND_ALLOC, d_alloc 1 */

    /* step 7: partial write (clipped, progress) -> pending BYTES; a live
     * snd_buf > 0 at sample time is inconsistent -> UNKNOWN; then 0 -> BYTES */
    LOCK_TCPIP_CORE();
    s_fake_a.snd_queuelen = 11;
    qpd_wm_attempt(a, 4096, 100);
    qpd_tw_commit(a, 100, 12);                     /* +1 pbuf */
    qpd_wm_tcpwrite(a, 100, ERR_OK);
    qpd_wm_done(a, 0);
    UNLOCK_TCPIP_CORE();
    qpd_st_sample(500, 12, 6);                     /* -> PEND_UNKNOWN, d_bytewait 1 */
    qpd_st_sample(0, 12, 7);                       /* -> PEND_BYTES, no deltas */

    /* step 8: every hook on a NON-target pcb must be ignored */
    LOCK_TCPIP_CORE();
    qpd_write_begin(b, 9999);
    qpd_wm_attempt(b, 32, 0);
    qpd_tw_state(b); qpd_tw_bytes(b, 32); qpd_tw_qfull(b, 32); qpd_tw_qproj(b, 32, 99);
    qpd_tw_alloc(b, 0); qpd_tw_segfail(b); qpd_cs_memp(b); qpd_cs_hdr(b);
    qpd_tw_commit(b, 32, 5);
    qpd_wm_tcpwrite(b, 32, ERR_MEM);
    qpd_wm_done(b, 1);
    /* step 9: remaining tcp_write_checks() sites, and a second write size */
    qpd_tw_bytes(a, 64);
    qpd_tw_state(a);
    qpd_write_begin(a, 4096);
    UNLOCK_TCPIP_CORE();
    qpd_note_nodelay(0);

    /* counters */
    qpd_st_chk("wr_count", g_qc.wr_count, 2);
    qpd_st_chk("wr_len_min", g_qc.wr_len_min, 32);
    qpd_st_chk("wr_len_max", g_qc.wr_len_max, 4096);
    qpd_st_chk("wr_bytes", g_qc.wr_bytes, 4128);
    qpd_st_chk("wm_attempts", g_qc.wm_attempts, 7);
    qpd_st_chk("wm_avail_zero", g_qc.wm_avail_zero, 1);
    qpd_st_chk("wm_avail_partial", g_qc.wm_avail_partial, 1);
    qpd_st_chk("wm_progress", g_qc.wm_progress, 2);
    qpd_st_chk("wm_zero_len_ok", g_qc.wm_zero_len_ok, 1);
    qpd_st_chk("wm_errmem", g_qc.wm_errmem, 4);
    qpd_st_chk("wm_err_other", g_qc.wm_err_other, 0);
    qpd_st_chk("wm_finished", g_qc.wm_finished, 1);
    qpd_st_chk("wm_left_pending", g_qc.wm_left_pending, 6);
    qpd_st_chk("tw_commit", g_qc.tw_commit, 2);
    qpd_st_chk("tw_commit_zero_len", g_qc.tw_commit_zero_len, 1);
    qpd_st_chk("tw_commit_bytes", g_qc.tw_commit_bytes, 132);
    qpd_st_chk("tw_pbuf_added", g_qc.tw_pbuf_added, 2);
    qpd_st_chk("tw_pbuf_hist1", g_qc.tw_pbuf_hist[1], 2);
    qpd_st_chk("tw_state", g_qc.tw_state, 1);
    qpd_st_chk("tw_bytes", g_qc.tw_bytes, 1);
    qpd_st_chk("tw_qfull", g_qc.tw_qfull, 1);
    qpd_st_chk("tw_qproj", g_qc.tw_qproj, 1);
    qpd_st_chk("tw_segfail", g_qc.tw_segfail, 1);
    qpd_st_chk("tw_alloc_seg_copy", g_qc.tw_alloc[QPD_ALLOC_SEG_COPY], 1);
    qpd_st_chk("cs_memp", g_qc.cs_memp, 1);
    qpd_st_chk("cs_hdr", g_qc.cs_hdr, 0);
    qpd_st_chk("last_qfull_queuelen", g_qc.lq_full_queuelen, Q);
    qpd_st_chk("last_qfull_snd_buf", g_qc.lq_full_snd_buf, BIG);
    qpd_st_chk("last_qproj_cur", g_qc.lq_proj_cur, Q - 1);
    qpd_st_chk("last_qproj_proj", g_qc.lq_proj_proj, Q + 1);
    qpd_st_chk("nodelay_ret", (rt_uint32_t)g_qc.nodelay_ret, 0);
    qpd_st_chk("nodelay_noted", g_qc.nodelay_noted, 1);
    /* sample classes */
    qpd_st_chk("s_count", g_qs.count, 8);
    qpd_st_chk("s_no_pending", g_qs.cls[QPD_C_NO_PENDING], 1);
    qpd_st_chk("s_pend_bytes", g_qs.cls[QPD_C_PEND_BYTES], 2);
    qpd_st_chk("s_pend_qfull", g_qs.cls[QPD_C_PEND_QFULL], 1);
    qpd_st_chk("s_pend_qproj", g_qs.cls[QPD_C_PEND_QPROJ], 1);
    qpd_st_chk("s_pend_alloc", g_qs.cls[QPD_C_PEND_ALLOC], 2);
    qpd_st_chk("s_pend_unknown", g_qs.cls[QPD_C_PEND_UNKNOWN], 1);
    qpd_st_chk("s_pendq_space", g_qs.pendq_space, 2);
    qpd_st_chk("s_qfull_live_full", g_qs.qfull_live_full, 1);
    qpd_st_chk("s_nodelay_set", g_qs.nodelay_set, 8);
    qpd_st_chk("s_ring_misalign", g_qs.ring_misalign, 0);
    /* per-sample deltas */
    qpd_st_chk("ring0_bytewait", g_qpd_ring[0].d_bytewait, 1);
    qpd_st_chk("ring1_qfull", g_qpd_ring[1].d_qfull, 1);
    qpd_st_chk("ring2_commit", g_qpd_ring[2].d_commit, 1);
    qpd_st_chk("ring2_pbuf", g_qpd_ring[2].d_pbuf, 1);
    qpd_st_chk("ring3_qproj", g_qpd_ring[3].d_qproj, 1);
    qpd_st_chk("ring4_alloc", g_qpd_ring[4].d_alloc, 1);
    qpd_st_chk("ring5_alloc", g_qpd_ring[5].d_alloc, 1);
    qpd_st_chk("ring6_bytewait", g_qpd_ring[6].d_bytewait, 1);
    sum = 0;
    for (i = 0; i < 8; i++)
    {
        const qpd_slot_t *t = &g_qpd_ring[i];
        sum += t->d_bytewait + t->d_qfull + t->d_qproj + t->d_alloc + t->d_commit + t->d_pbuf;
    }
    qpd_st_chk("ring_delta_total", sum, 10);
    qpd_st_chk("ring7_cls", g_qpd_ring[7].cls, QPD_C_PEND_BYTES);
    qpd_st_chk("ring7_flags", g_qpd_ring[7].flags, 3);

    /* output path: the host-side checker re-verifies this dump */
    qpd_print_dump();

    /* reset path */
    LOCK_TCPIP_CORE();
    qpd_set_target(RT_NULL);
    UNLOCK_TCPIP_CORE();
    qpd_reset("qpd_selftest_reset");
    sum = g_qc.wr_count + g_qc.wr_len_max + g_qc.wr_bytes + g_qc.wm_attempts +
          g_qc.wm_avail_zero + g_qc.wm_avail_partial + g_qc.wm_progress +
          g_qc.wm_zero_len_ok + g_qc.wm_errmem + g_qc.wm_err_other + g_qc.wm_finished +
          g_qc.wm_left_pending + g_qc.tw_commit + g_qc.tw_commit_zero_len +
          g_qc.tw_commit_bytes + g_qc.tw_pbuf_added + g_qc.tw_state + g_qc.tw_bytes +
          g_qc.tw_qfull + g_qc.tw_qproj + g_qc.tw_segfail + g_qc.cs_memp + g_qc.cs_hdr +
          g_qc.nodelay_noted + g_qc.pending + g_qc.reason + g_qs.count +
          g_qs.pendq_space + g_qs.qfull_live_full + g_qs.nodelay_set + g_qs.ring_misalign;
    for (i = 0; i < QPD_ALLOC_SITES; i++) { sum += g_qc.tw_alloc[i]; }
    for (i = 0; i < 6; i++)               { sum += g_qc.tw_pbuf_hist[i]; }
    for (i = 0; i < QPD_CLASSES; i++)     { sum += g_qs.cls[i]; }
    qpd_st_chk("after_reset_sum", sum, 0);
    qpd_st_chk("after_reset_target_null", (g_qpd_target == RT_NULL) ? 1u : 0u, 1);
    qpd_print_dump();

    rt_kprintf("QPD_SELFTEST_RESULT %s checks=%d failed=%d image=%s\n",
               s_st_failed ? "FAIL" : "PASS", s_st_checks, s_st_failed, TFG_QPILOT_IMAGE);
    return s_st_failed ? -1 : 0;
}

#ifdef FINSH_USING_MSH
#include <finsh.h>
MSH_CMD_EXPORT(qdiag_dump, exploratory queue-count pilot: print diagnostic counters as JSON);
MSH_CMD_EXPORT(qdiag_trace, exploratory queue-count pilot: print per-sample diagnostic series);
MSH_CMD_EXPORT(qdiag_cfg, exploratory queue-count pilot: print the pilot build configuration);
MSH_CMD_EXPORT(qdiag_selftest, exploratory queue-count pilot: synthetic counter and reset check);
#endif /* FINSH_USING_MSH */

#endif /* TFG_QPILOT_DIAG */
