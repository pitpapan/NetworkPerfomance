#!/usr/bin/env python3
"""
Analysis for the EXPLORATORY queue-count pilot.

Usage:
  analyse.py [--raw DIR] [--out DIR] [--schedule FILE]
      Gate every scheduled attempt that has a raw directory (plus any extra
      replacement directory listed in the schedule), compute the windowed
      metrics, write <out>/results.csv (one row per attempt, including
      invalid and aborted ones, with raw-file paths), <out>/processed/*.json
      and <out>/processed/summary.json, and print the mechanical evaluation
      of the pre-registered GO / STOP / INCONCLUSIVE rule (protocol.md).

Window: guest samples with tick in [first_sample_tick + 3 s,
first_sample_tick + 60 s) -- the same rule as
experiment/scripts/compute_discard_windowed_mechfrac.py; host per-second
rows with 3 <= t_start < 60.

Derived files go to <out>; raw attempt directories are only read.
"""
import argparse
import csv
import json
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
QP_DIR = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import gate_attempt as G  # noqa: E402

MSS = 1460
# protocol.md v1 (63d5d17) as amended by protocol_amendment_01.md (before any measurement)
# and protocol_amendment_02.md (dual-clock stop rule; before any real attempt)
PROTOCOL_VERSION = "v1+A01+A02"
CLASS_KEYS = ["no_pending", "pend_bytes", "pend_qfull", "pend_qproj", "pend_alloc", "pend_unknown"]

# Pre-registered screening thresholds (protocol.md, "Decision rule"). Not to
# be changed after data without a separately versioned decision.
TH = dict(
    g1_queue_pending_frac_min=0.50,     # A3: queue-class samples / window samples
    g1_space_frac_min=0.95,             # A3: of those, live snd_buf >= one write
    g1_pend_bytes_frac_max=0.05,        # A3: byte-wait samples / window samples
    tput_ratio_min=1.20,                # A4/A3 in BOTH pairs (screening, not statistics)
    g3_queue_pending_frac_max=0.05,     # A1 and A2: queue-class samples / window samples
    g3_tput_change_max=0.20,            # |A2/A1 - 1| in both pairs
    s1_queue_pending_frac_max=0.05,     # STOP: A3 below this (and no refusals) = limit not active
    sat_qemu_exec_ms_median=900.0,      # QEMU CPU ms per wall second (screening for saturation)
    unknown_frac_max=0.05,              # diag inconsistency in A3/A4
    qfull_fresh_frac_min=0.95,          # PEND_QFULL samples whose live queue is at the limit
    window_slack_frac_min=0.95,         # queue-class samples with inflight <= min(cwnd,snd_wnd)-MSS
)


def pct(xs, p):
    if not xs:
        return None
    xs = sorted(xs)
    k = (len(xs) - 1) * p / 100.0
    f = int(k)
    c = min(f + 1, len(xs) - 1)
    return xs[f] + (xs[c] - xs[f]) * (k - f)


def mean(xs):
    return (sum(xs) / float(len(xs))) if xs else None


def read_rows(path):
    if not os.path.exists(path):
        return []
    return [[int(x) for x in l.strip().split(",")] for l in open(path) if l[:1].isdigit()]


def kv(path):
    out = {}
    if os.path.exists(path):
        for l in open(path):
            if "=" in l:
                k, v = l.strip().split("=", 1)
                out[k] = v
    return out


def ping_stats(path):
    if not os.path.exists(path):
        return None
    for l in open(path):
        if l.startswith("rtt min/avg/max/mdev"):
            v = l.split("=")[1].strip().split()[0].split("/")
            return dict(min=float(v[0]), avg=float(v[1]), max=float(v[2]), mdev=float(v[3]))
    return None


def hostmon_window(path, t_from, t_to):
    if not os.path.exists(path) or t_from is None:
        return None
    rows = []
    with open(path) as f:
        r = csv.DictReader(f)
        for row in r:
            try:
                u = float(row["unix"])
            except (KeyError, ValueError):
                continue
            if t_from <= u < t_to:
                rows.append(row)
    if not rows:
        return dict(n=0)
    qe = [float(r["qemu_exec_ms"]) for r in rows]
    qd = [float(r["qemu_rundelay_ms"]) for r in rows]
    idle = []
    for r in rows:
        tot = sum(float(r[k]) for k in ("cpu_user", "cpu_nice", "cpu_sys", "cpu_idle", "cpu_iowait",
                                        "cpu_irq", "cpu_softirq", "cpu_steal"))
        if tot > 0:
            idle.append(float(r["cpu_idle"]) / tot)
    return dict(n=len(rows), qemu_exec_ms_median=statistics.median(qe), qemu_exec_ms_max=max(qe),
                qemu_rundelay_ms_p95=pct(qd, 95), qemu_rundelay_ms_max=max(qd),
                load1_max=max(float(r["load1"]) for r in rows),
                cpu_idle_frac_min=min(idle) if idle else None,
                cpu_steal_sum=sum(float(r["cpu_steal"]) for r in rows))


def metrics(adir, meta, gate):
    m = dict(run_id=meta.get("run_id"))
    wb = int(meta.get("write_bytes", 0))
    q = int(meta.get("tcp_snd_queuelen", 0))
    it = read_rows(os.path.join(adir, "instr.trace"))
    qt = read_rows(os.path.join(adir, "qdiag.trace"))
    d = G.jload(os.path.join(adir, "instr_dump.json")) or {}
    qd = G.jload(os.path.join(adir, "qdiag_dump.json")) or {}
    tps = d.get("sampler", {}).get("tick_per_second", 100)

    # ---- host throughput --------------------------------------------------
    csvp = os.path.join(adir, "host_iperf.csv")
    if os.path.exists(csvp) and os.path.getsize(csvp):
        conns, summ, _ = G.host_connections(csvp)
        if conns:
            rows = list(conns.values())[0]
            win = [bps for _, a, bps in rows if G.DISCARD_S <= a < G.DURATION_S]
            m["host_window_rows"] = len(win)
            m["tput_window_mbps"] = (mean(win) / 1e6) if win else None
            m["tput_window_cv"] = (statistics.pstdev(win) / mean(win)) if len(win) > 1 and mean(win) else None
            m["tput_window_min_row_mbps"] = (min(win) / 1e6) if win else None
        if summ:
            s = list(summ.values())[0]
            m.update(host_total_bytes=s["bytes"], host_duration_s=s["end"] - s["start"],
                     tput_total_mbps=s["bps"] / 1e6)

    # ---- guest window -----------------------------------------------------
    if it:
        t0 = it[0][1]
        lo, hi = t0 + G.DISCARD_S * tps, t0 + G.DURATION_S * tps
        qmap = {r[0]: r for r in qt}
        W = [r for r in it if lo <= r[1] < hi]
        m["window_samples"] = len(W)
        if W:
            sb = [r[2] for r in W]; cw = [r[3] for r in W]; sw = [r[4] for r in W]
            ql = [r[5] for r in W]; us = [r[6] for r in W]; inf = [r[7] for r in W]
            m.update(
                snd_buf_mean=mean(sb), snd_buf_median=statistics.median(sb), snd_buf_p5=pct(sb, 5),
                snd_buf_min=min(sb), snd_buf_ge_write_frac=sum(1 for x in sb if x >= wb) / float(len(sb)),
                snd_buf_zero_frac=sum(1 for x in sb if x == 0) / float(len(sb)),
                queuelen_max=max(ql), queuelen_median=statistics.median(ql), queuelen_p95=pct(ql, 95),
                queuelen_at_limit_frac=sum(1 for x in ql if x >= q) / float(len(ql)),
                queuelen_ge_limit_minus1_frac=sum(1 for x in ql if x >= q - 1) / float(len(ql)),
                inflight_mean=mean(inf), inflight_median=statistics.median(inf), inflight_max=max(inf),
                cwnd_mean=mean(cw), cwnd_min=min(cw), snd_wnd_mean=mean(sw), snd_wnd_min=min(sw),
                unsent_mean=mean(us), unsent_nonzero_frac=sum(1 for x in us if x > 0) / float(len(us)),
            )
            bpq = [(r[7] + r[6]) / float(r[5]) for r in W if r[5] > 0]
            m["queued_bytes_per_queue_entry_median"] = statistics.median(bpq) if bpq else None
            # diagnostic classes, joined on n (tick equality checked by the gate)
            J = [(r, qmap.get(r[0])) for r in W]
            J = [(r, x) for r, x in J if x is not None and x[1] == r[1]]
            m["window_joined_samples"] = len(J)
            if J:
                n = float(len(J))
                cls = [x[2] for _, x in J]
                for i, k in enumerate(CLASS_KEYS):
                    m["frac_" + k] = sum(1 for c in cls if c == i) / n
                qcls = [(r, x) for r, x in J if x[2] in (2, 3)]
                m["frac_queue_pending"] = len(qcls) / n
                m["queue_pending_space_frac"] = (sum(1 for r, _ in qcls if r[2] >= wb) / float(len(qcls))
                                                 if qcls else None)
                qf = [(r, x) for r, x in J if x[2] == 2]
                m["qfull_live_at_limit_frac"] = (sum(1 for r, _ in qf if r[5] >= q) / float(len(qf))
                                                 if qf else None)
                m["queue_pending_window_slack_frac"] = (
                    sum(1 for r, _ in qcls if r[7] <= min(r[3], r[4]) - MSS) / float(len(qcls)) if qcls else None)
                sums = dict(zip(["bytewait", "qfull", "qproj", "alloc", "commit", "pbuf"],
                                [sum(x[4 + j] for _, x in J) for j in range(6)]))
                span_s = (J[-1][0][1] - J[0][0][1]) / float(tps) if len(J) > 1 else None
                m["window_span_s"] = span_s
                for k, v in sums.items():
                    m["win_" + k] = v
                    m["win_%s_per_s" % k] = (v / span_s) if span_s else None
                m["win_queue_refusals"] = sums["qfull"] + sums["qproj"]
                m["win_pbuf_per_commit"] = (sums["pbuf"] / float(sums["commit"])) if sums["commit"] else None
    # ---- whole-run diagnostic counters (dump) -----------------------------
    for k in ("wr_count", "wr_len_min", "wr_len_max", "wm_attempts", "wm_avail_zero", "wm_avail_partial",
              "wm_errmem", "wm_left_pending", "tw_commit", "tw_commit_zero_len", "tw_pbuf_added", "tw_pbuf_hist",
              "tw_qfull@tcp_out.c:336", "tw_qproj@tcp_out.c:625", "tw_segfail@tcp_out.c:629",
              "cs_memp_seg@tcp_out.c:180", "cs_hdr@tcp_out.c:202", "tw_bytes@tcp_out.c:324",
              "alloc_concat_copy@tcp_out.c:508", "alloc_seg_copy@tcp_out.c:574", "alloc_seg_hdr@tcp_out.c:610",
              "last_qproj_cur", "last_qproj_proj", "s_pend_unknown"):
        if k in qd:
            m["run_" + k.split("@")[0]] = qd[k]
    allocs = sum(v for k, v in qd.items() if k.startswith(("alloc_", "tw_segfail", "cs_memp", "cs_hdr")))
    m["run_alloc_failures_total"] = allocs if qd else None
    for k in ("nrtx_max", "nrtx_nonzero_count", "stale_count", "gap_max_ticks", "sample_count",
              "snd_queuelen_max", "cwnd_max", "snd_wnd_max"):
        m["instr_" + k] = d.get(k)
    w = (gate or {}).get("window") or {}
    if w.get("windowed"):
        for k, v in w["windowed"]["fraction_pct"].items():
            m["formal_window_mech_%s_pct" % k] = v
    # ---- network / host ---------------------------------------------------
    a, b = kv(os.path.join(adir, "tap0_stats_pre.txt")), kv(os.path.join(adir, "tap0_stats_post.txt"))
    try:
        rxp = int(b["rx_packets"]) - int(a["rx_packets"]); rxb = int(b["rx_bytes"]) - int(a["rx_bytes"])
        txp = int(b["tx_packets"]) - int(a["tx_packets"])
        m.update(tap0_rx_packets=rxp, tap0_rx_mean_frame_bytes=(rxb / float(rxp)) if rxp else None,
                 tap0_tx_packets=txp, tap0_tx_per_rx=(txp / float(rxp)) if rxp else None,
                 tap0_drops=sum(int(b[k]) - int(a[k]) for k in ("rx_dropped", "tx_dropped", "rx_errors", "tx_errors")))
    except (KeyError, ValueError):
        pass
    qdl = (gate or {}).get("qdisc_delta")
    if qdl:
        m.update(qdisc_pkt=qdl["pkt"], qdisc_dropped=qdl["dropped"], qdisc_overlimits=qdl["overlimits"])
    m["ping"] = ping_stats(os.path.join(adir, "ping_pre.txt"))
    try:
        t_cli = float(meta.get("client_cmd_unix"))
    except (TypeError, ValueError):
        t_cli = None
    m["hostmon"] = hostmon_window(os.path.join(adir, "hostmon.csv"),
                                  t_cli + G.DISCARD_S if t_cli else None, t_cli + G.DURATION_S if t_cli else None)
    return m


def read_schedule(path):
    with open(path) as f:
        return [r for r in csv.DictReader(f)]


def per_s(m):
    r, sp = m.get("win_queue_refusals"), m.get("window_span_s")
    return (r / sp) if r is not None and sp else None


def per_commit(m):
    r, c = m.get("win_queue_refusals"), m.get("win_commit")
    return (r / float(c)) if r is not None and c else None


def flag(ok):
    return "PASS" if ok else "FAIL"


def evaluate(att):
    """att: {cell: {pair: metrics}} for VALID_* real attempts only."""
    ev = dict(criteria={}, stop={}, notes=[])
    C, S = ev["criteria"], ev["stop"]
    A1, A2, A3, A4 = (att.get(c, {}) for c in ("A1", "A2", "A3", "A4"))
    pairs = ["1", "2"]

    def have(cell, k):
        return cell.get(k) is not None

    # G1: A3 direct queue limitation while byte space remains (every valid A3 attempt, >=2 required)
    g1 = []
    for k in pairs:
        if have(A3, k):
            x = A3[k]
            g1.append(dict(pair=k, refusals=x.get("win_queue_refusals"), qfrac=x.get("frac_queue_pending"),
                           space=x.get("queue_pending_space_frac"), bytes=x.get("frac_pend_bytes"),
                           ok=(x.get("win_queue_refusals") or 0) > 0
                           and (x.get("frac_queue_pending") or 0) >= TH["g1_queue_pending_frac_min"]
                           and (x.get("queue_pending_space_frac") or 0) >= TH["g1_space_frac_min"]
                           and (x.get("frac_pend_bytes") if x.get("frac_pend_bytes") is not None else 1)
                           <= TH["g1_pend_bytes_frac_max"]))
    C["G1_A3_queue_limited_with_byte_space"] = dict(evaluable=len(g1) == 2, detail=g1,
                                                     ok=len(g1) == 2 and all(r["ok"] for r in g1))
    # G2 (v1 + amendment 01): goodput A4/A3 >= 1.20 in BOTH pairs. Queue-refusal
    # counts are DESCRIPTIVE only -- v1's "A4 fewer refusals" condition was removed
    # before any measurement (protocol_amendment_01.md): a larger queue can raise
    # goodput while still binding, and refusals scale with the retry (ACK) rate.
    g2 = []
    for k in pairs:
        if have(A3, k) and have(A4, k):
            r3, r4 = A3[k], A4[k]
            ratio = (r4["tput_window_mbps"] / r3["tput_window_mbps"]) if r3.get("tput_window_mbps") else None
            g2.append(dict(pair=k, ratio=ratio, faster=ratio is not None and ratio >= TH["tput_ratio_min"],
                           descriptive=dict(
                               refusals_A3=r3.get("win_queue_refusals"), refusals_A4=r4.get("win_queue_refusals"),
                               refusals_per_s_A3=per_s(r3), refusals_per_s_A4=per_s(r4),
                               refusals_per_commit_A3=per_commit(r3), refusals_per_commit_A4=per_commit(r4),
                               A4_fewer_refusals=(r4.get("win_queue_refusals") or 0)
                               < (r3.get("win_queue_refusals") or 0))))
    C["G2_A4_goodput_ratio_ge_threshold_both_pairs"] = dict(
        evaluable=len(g2) == 2, detail=g2, ok=len(g2) == 2 and all(r["faster"] for r in g2))
    # Descriptive (amendment 01 interpretation note): does A4 itself still show
    # queue-limit evidence? If so, a GO means the cap was raised, not removed.
    ev["a4_queue_limit_descriptive"] = [
        dict(pair=k, frac_queue_pending=A4[k].get("frac_queue_pending"),
             queue_pending_space_frac=A4[k].get("queue_pending_space_frac"),
             queuelen_at_limit_frac=A4[k].get("queuelen_at_limit_frac"),
             win_queue_refusals=A4[k].get("win_queue_refusals"),
             still_queue_limited=(A4[k].get("win_queue_refusals") or 0) > 0
             and (A4[k].get("frac_queue_pending") or 0) >= TH["g1_queue_pending_frac_min"])
        for k in pairs if have(A4, k)]
    # G3: 4096-B control shows no comparable queue effect
    g3 = []
    for k in pairs:
        if have(A1, k) and have(A2, k):
            r1, r2 = A1[k], A2[k]
            ratio = (r2["tput_window_mbps"] / r1["tput_window_mbps"]) if r1.get("tput_window_mbps") else None
            g3.append(dict(pair=k, ratio=ratio, qfrac_A1=r1.get("frac_queue_pending"),
                           qfrac_A2=r2.get("frac_queue_pending"),
                           ok=ratio is not None and abs(ratio - 1) <= TH["g3_tput_change_max"]
                           and (r1.get("frac_queue_pending") or 0) <= TH["g3_queue_pending_frac_max"]
                           and (r2.get("frac_queue_pending") or 0) <= TH["g3_queue_pending_frac_max"]))
    C["G3_4096B_control_no_queue_effect"] = dict(evaluable=len(g3) == 2, detail=g3,
                                                  ok=len(g3) == 2 and all(r["ok"] for r in g3))
    # G4: no measured competing cause in A3/A4
    g4 = []
    for cell, name in ((A3, "A3"), (A4, "A4")):
        for k in pairs:
            if have(cell, k):
                x = cell[k]
                hm = x.get("hostmon") or {}
                why = []
                if (x.get("win_alloc") or 0) > 0 or (x.get("run_alloc_failures_total") or 0) > 0:
                    why.append("pbuf/segment allocation failures")
                if (x.get("qdisc_dropped") or 0) or (x.get("qdisc_overlimits") or 0) or (x.get("tap0_drops") or 0):
                    why.append("drops on the path")
                if (x.get("instr_nrtx_max") or 0) > 0:
                    why.append("retransmission activity (nrtx_max>0)")
                if x.get("validity_class") == "VALID_ANOMALOUS":
                    why.append("N8 throughput anomaly")
                if hm.get("qemu_exec_ms_median") is not None and hm["qemu_exec_ms_median"] >= TH["sat_qemu_exec_ms_median"]:
                    why.append("QEMU CPU saturation screening flag")
                if not hm.get("n"):
                    why.append("no host telemetry in window")
                ws = x.get("queue_pending_window_slack_frac")
                if ws is not None and ws < TH["window_slack_frac_min"]:
                    why.append("TCP window (cwnd/snd_wnd) close to binding")
                g4.append(dict(attempt="%s_%s" % (name, k), competing=why, ok=not why))
    C["G4_no_measured_competing_cause"] = dict(evaluable=len(g4) == 4, detail=g4,
                                                ok=len(g4) == 4 and all(r["ok"] for r in g4))

    # STOP conditions
    s1 = [dict(pair=r["pair"], refusals=r["refusals"], qfrac=r["qfrac"]) for r in g1
          if (r["refusals"] or 0) == 0 or (r["qfrac"] or 0) < TH["s1_queue_pending_frac_max"]]
    S["S1_count_limit_not_active"] = dict(met=len(g1) >= 1 and len(s1) == len(g1), detail=s1)
    s2 = [r for r in g2 if r["ratio"] is None or r["ratio"] < TH["tput_ratio_min"]]
    S["S2_no_repeatable_q_effect"] = dict(met=len(g2) == 2 and len(s2) >= 1, detail=s2)
    s3 = [r for r in g4 if any(w in ("QEMU CPU saturation screening flag", "drops on the path",
                                     "N8 throughput anomaly") for w in r["competing"])]
    S["S3_platform_saturation_or_path_problem"] = dict(met=len(s3) >= 1, detail=s3)
    amb = []
    if len(g2) == 2 and all(r["ratio"] for r in g2):
        hi = [r["ratio"] >= TH["tput_ratio_min"] for r in g2]
        lo = [r["ratio"] <= 1 / TH["tput_ratio_min"] for r in g2]
        if any(hi) and any(lo):
            amb.append("A3->A4 throughput changes in opposite directions between pairs")
    for cell, name in ((A3, "A3"), (A4, "A4")):
        for k in pairs:
            if have(cell, k):
                x = cell[k]
                if (x.get("frac_pend_unknown") or 0) > TH["unknown_frac_max"]:
                    amb.append("%s_%s: PEND_UNKNOWN fraction %.3f" % (name, k, x["frac_pend_unknown"]))
                f = x.get("qfull_live_at_limit_frac")
                if f is not None and f < TH["qfull_fresh_frac_min"]:
                    amb.append("%s_%s: only %.3f of PEND_QFULL samples have a full live queue" % (name, k, f))
    S["S4_ambiguous_or_inconsistent"] = dict(met=bool(amb), detail=amb)

    evaluable = all(C[k]["evaluable"] for k in C)
    if not any(att.get(c) for c in ("A1", "A2", "A3", "A4")):
        ev["verdict"] = "NOT_EVALUATED"
        ev["notes"].append("no valid real attempt exists; the decision rule was not evaluated")
        return ev
    if any(S[k]["met"] for k in S):
        verdict = "STOP"
    elif evaluable and all(C[k]["ok"] for k in C):
        verdict = "GO"
    else:
        verdict = "INCONCLUSIVE"
    if not evaluable:
        ev["notes"].append("not every criterion is evaluable (missing valid attempts); no extra attempts are "
                           "authorized by this protocol")
    ev["verdict"] = verdict
    return ev


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=G.RAW)
    ap.add_argument("--out", default=QP_DIR)
    ap.add_argument("--schedule", default=os.path.join(QP_DIR, "schedule.csv"))
    a = ap.parse_args()

    sched = read_schedule(a.schedule)
    os.makedirs(os.path.join(a.out, "processed"), exist_ok=True)
    rows, valid = [], {}
    cols = ["order", "run_id", "cell", "kind", "pair", "write_bytes", "tcp_snd_queuelen", "status",
            "validity_class", "invalid_reasons", "anomalies", "tput_window_mbps", "tput_total_mbps",
            "host_duration_s", "guest_span_s", "guest_host_clock_ratio", "window_samples", "frac_queue_pending", "frac_pend_bytes",
            "frac_no_pending", "frac_pend_unknown", "queue_pending_space_frac", "win_queue_refusals",
            "win_qfull", "win_qproj", "win_bytewait", "win_alloc", "win_pbuf_per_commit",
            "snd_buf_median", "queuelen_max", "queuelen_median", "queuelen_at_limit_frac", "inflight_median",
            "cwnd_mean", "snd_wnd_mean", "queued_bytes_per_queue_entry_median", "tap0_rx_mean_frame_bytes",
            "tap0_tx_per_rx", "qdisc_dropped", "instr_nrtx_max", "ping_avg_ms", "qemu_exec_ms_median",
            "qemu_rundelay_ms_p95", "formal_window_mech_app_limited_pct", "raw_dir", "console_log",
            "host_csv", "instr_trace", "qdiag_trace", "instr_dump", "qdiag_dump", "hostmon_csv"]
    for s in sched:
        adir = os.path.join(a.raw, "attempts", s["run_id"])
        row = {k: s.get(k, "") for k in ("order", "run_id", "cell", "kind", "pair")}
        if not os.path.isdir(adir):
            row.update(status="NOT_RUN", validity_class="", raw_dir="")
            rows.append(row)
            continue
        meta = G.read_meta(os.path.join(adir, "meta.txt"))
        gate = G.gate_attempt(adir)
        met = metrics(adir, meta, gate) if gate["validity_class"] != "ABORTED_PREMEASUREMENT" else {}
        met["validity_class"] = gate["validity_class"]
        if gate.get("guest_span_s") and met.get("host_duration_s"):
            met["guest_host_clock_ratio"] = gate["guest_span_s"] / met["host_duration_s"]
        with open(os.path.join(a.out, "processed", s["run_id"] + ".gate.json"), "w") as f:
            json.dump(gate, f, indent=1)
        with open(os.path.join(a.out, "processed", s["run_id"] + ".metrics.json"), "w") as f:
            json.dump(met, f, indent=1)
        rel = lambda p: os.path.relpath(p, os.path.join(a.raw, "..", "..", "..", ".."))  # noqa: E731
        row.update(status=meta.get("outcome", ""), validity_class=gate["validity_class"],
                   invalid_reasons=" | ".join(gate["invalid_reasons"]), anomalies=" | ".join(gate["anomalies"]),
                   write_bytes=meta.get("write_bytes"), tcp_snd_queuelen=meta.get("tcp_snd_queuelen"),
                   guest_span_s=gate.get("guest_span_s"), raw_dir=rel(adir),
                   console_log=rel(os.path.join(adir, "console.log")),
                   host_csv=rel(os.path.join(adir, "host_iperf.csv")),
                   instr_trace=rel(os.path.join(adir, "instr.trace")),
                   qdiag_trace=rel(os.path.join(adir, "qdiag.trace")),
                   instr_dump=rel(os.path.join(adir, "instr_dump.json")),
                   qdiag_dump=rel(os.path.join(adir, "qdiag_dump.json")),
                   hostmon_csv=rel(os.path.join(adir, "hostmon.csv")))
        for k in cols:
            if k in met and k not in row:
                row[k] = met[k]
        row["ping_avg_ms"] = (met.get("ping") or {}).get("avg")
        row["qemu_exec_ms_median"] = (met.get("hostmon") or {}).get("qemu_exec_ms_median")
        row["qemu_rundelay_ms_p95"] = (met.get("hostmon") or {}).get("qemu_rundelay_ms_p95")
        rows.append(row)
        if s["kind"] == "attempt" and gate["validity_class"] in ("VALID_NORMAL", "VALID_ANOMALOUS"):
            valid.setdefault(s["cell"], {})[s["pair"]] = met

    def fmt(v):
        if isinstance(v, float):
            return "%.6g" % v
        return "" if v is None else str(v)

    with open(os.path.join(a.out, "results.csv"), "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(cols)
        for r in rows:
            w.writerow([fmt(r.get(k)) for k in cols])

    ev = evaluate(valid)
    cells = {}
    for c, d in valid.items():
        t = [m["tput_window_mbps"] for m in d.values() if m.get("tput_window_mbps") is not None]
        cells[c] = dict(n_valid=len(d), tput_window_mbps=t, tput_mean=mean(t),
                        tput_range_frac=((max(t) - min(t)) / mean(t)) if len(t) > 1 and mean(t) else None)
    summary = dict(protocol_version=PROTOCOL_VERSION, thresholds=TH, cells=cells, evaluation=ev,
                   attempts=[{k: r.get(k) for k in ("run_id", "cell", "kind", "status", "validity_class")}
                             for r in rows])
    with open(os.path.join(a.out, "processed", "summary.json"), "w") as f:
        json.dump(summary, f, indent=1, default=str)

    print("== queue-count pilot: %d scheduled, %d with raw data, %d valid real attempts ==" % (
        len(sched), sum(1 for r in rows if r.get("status") != "NOT_RUN"),
        sum(len(v) for v in valid.values())))
    for r in rows:
        print("  %-18s %-4s %-7s %-22s %-16s tput_win=%s Mbps" % (r["run_id"], r["cell"], r["kind"],
                                                                 r.get("status", ""), r.get("validity_class", ""),
                                                                 fmt(r.get("tput_window_mbps"))))
    for k, v in ev["criteria"].items():
        print("  %-42s evaluable=%-5s %s" % (k, v["evaluable"], flag(v["ok"])))
    for k, v in ev["stop"].items():
        print("  %-42s met=%s %s" % (k, v["met"], v["detail"] if v["met"] else ""))
    for x in ev.get("a4_queue_limit_descriptive", []):
        print("  descriptive: A4 pair %s still_queue_limited=%s (refusals=%s, queue-pending frac=%s)" % (
            x["pair"], x["still_queue_limited"], x["win_queue_refusals"], fmt(x["frac_queue_pending"])))
    print("VERDICT (mechanical rule, protocol %s): %s" % (PROTOCOL_VERSION, ev["verdict"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
