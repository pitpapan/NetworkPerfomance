#!/usr/bin/env python3
"""
alpha-1 formal analysis (alpha_protocol.md section 7). Reads only:
  experiment/formal_schedule.csv, experiment/formal_attempts.csv (ledger),
  experiment/results.csv (collector rows), and each attempt's raw files
  (instr.trace, instr_dump.json, ping_pre.txt, hostmon.csv, host_iperf.csv).
Writes docs/tfg_alpha/results/: run_table.csv, cell_summary.csv,
summary.json, results_tables.md, figures/*.svg. Never modifies inputs.

Contract points implemented here:
  - runs are the replication unit; per-cell mean/SD(n-1)/CV/min/max of the
    primary host [3,60) goodput; VALID_NORMAL and VALID_ANOMALOUS both count;
  - guest [3,60) state fractions per run with counts and denominators,
    mean/SD across runs, and the nominal precision objective
    (t(0.975,n-1)*s/sqrt(n) <= 2 pp) reported as met or not per state;
  - window summaries of snd_buf/snd_queuelen/cwnd/snd_wnd/inflight/unsent from
    the trace, labelled "window"; whole-run maxima from instr_dump labelled
    "whole-run";
  - host-only and guest-only quantities are never combined into a joint
    clock quantity. The one cross-quantity reported (goodput relative to
    TCP_SND_BUF*8/RTT) uses host-side numbers only (host goodput, host ping)
    and the configured constant.
Usage: analyse_formal.py [--out DIR]
"""
import csv
import json
import math
import os
import re
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
ROOT = os.path.abspath(os.path.join(EXP, "..", "..", ".."))
ATT = os.path.join(ROOT, "docs", "tfg_evidence", "raw_logs", "formal_alpha", "attempts")
OUT_DEFAULT = os.path.join(ROOT, "docs", "tfg_alpha", "results")
T975 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365}
BUF = {"L0": 8196, "L1": 16384, "L2": 32768, "STOCK": 8196, "PINNED": 8196}
LABEL = {"app": "byte space free", "unsent": "bytes exhausted, unsent queued",
         "ack": "bytes exhausted, all sent"}


def read_csv(p):
    with open(p, newline="") as f:
        return list(csv.DictReader(f))


def jload(p):
    t = open(p).read()
    return json.loads(re.search(r"\{.*\}", t, re.S).group(0))


def trace_window(adir, d):
    tps = d["sampler"]["tick_per_second"]
    lo = d["first_sample_tick"] + 3 * tps
    hi = d["first_sample_tick"] + 60 * tps
    rows = []
    pre_unsent = post_unsent = 0
    last_pre_unsent_s = 0.0
    for line in open(os.path.join(adir, "instr.trace")):
        p = line.strip().split(",")
        if len(p) == 8 and p[0].isdigit() and p[1].isdigit():
            r = [int(x) for x in p]
            if lo <= r[1] < hi:
                rows.append(r)
            elif r[6] > 0 and r[1] < lo:
                pre_unsent += 1
                last_pre_unsent_s = max(last_pre_unsent_s, (r[1] - d["first_sample_tick"]) / float(tps))
            elif r[6] > 0:
                post_unsent += 1
    n = len(rows)
    sb = [r[2] for r in rows]; cw = [r[3] for r in rows]; sw = [r[4] for r in rows]
    ql = [r[5] for r in rows]; un = [r[6] for r in rows]; inf = [r[7] for r in rows]
    buf = d["cfg"]["TCP_SND_BUF"]
    app = sum(1 for x in sb if x > 0)
    uns = sum(1 for x, u in zip(sb, un) if x == 0 and u > 0)
    return dict(
        win_n=n, win_app=app, win_unsent=uns, win_ack=n - app - uns,
        win_app_pct=100.0 * app / n, win_unsent_pct=100.0 * uns / n, win_ack_pct=100.0 * (n - app - uns) / n,
        win_snd_buf_mean=st.mean(sb), win_snd_buf_max=max(sb),
        win_snd_buf_ge_write_pct=100.0 * sum(1 for x in sb if x >= 4096) / n,
        win_queuelen_max=max(ql), win_queuelen_mean=st.mean(ql),
        win_cwnd_min=min(cw), win_cwnd_mean=st.mean(cw),
        win_cwnd_lt_buf_pct=100.0 * sum(1 for x in cw if x < buf) / n,
        win_snd_wnd_min=min(sw), win_snd_wnd_mean=st.mean(sw),
        win_snd_wnd_lt_buf_pct=100.0 * sum(1 for x in sw if x < buf) / n,
        win_inflight_mean=st.mean(inf), win_inflight_max=max(inf), win_inflight_min=min(inf),
        win_inflight_eq_buf_pct=100.0 * sum(1 for x in inf if x == buf) / n,
        win_unsent_nonzero=sum(1 for x in un if x > 0), win_unsent_max=max(un),
        pre_window_unsent_nonzero=pre_unsent, post_window_unsent_nonzero=post_unsent,
        last_pre_window_unsent_s=last_pre_unsent_s)


def ping_probes(adir):
    t = [float(x) for x in re.findall(r"time=([0-9.]+) ms", open(os.path.join(adir, "ping_pre.txt")).read())]
    return t


def hostmon(adir):
    rows = read_csv(os.path.join(adir, "hostmon.csv"))
    ex = [float(r["qemu_exec_ms"]) for r in rows]
    rd = [float(r["qemu_rundelay_ms"]) for r in rows]
    ts = [r["ts"] for r in rows]
    import datetime
    tt = [datetime.datetime.strptime(x, "%Y%m%d%H%M%S") for x in ts]
    gaps = sum(1 for a, b in zip(tt, tt[1:]) if (b - a).total_seconds() > 1)
    q = sorted(rd)
    return dict(qemu_exec_ms_median=st.median(ex), qemu_rundelay_ms_p95=q[int(0.95 * (len(q) - 1))],
                qemu_rundelay_ms_max=max(rd), hostmon_ts_gaps=gaps)


def n8_location(r):
    """Descriptive: does every flagged N8 bin start in the run's last 5 s bin?"""
    a = r["anomaly_reason"]
    if not a:
        return ""
    m = re.search(r"bin_start_seconds=\[([0-9, ]+)\]", a)
    starts = [int(x) for x in m.group(1).split(",")] if m else []
    dur = float(r["host_conn_duration_s"])
    last_bin_start = 3 + 5 * ((int(dur) - 3 - 1) // 5)   # bins of 5 s from t=3 over whole seconds
    if starts and all(s >= last_bin_start for s in starts):
        return "trailing_bin_only"
    return "interior"


def mean_sd(xs):
    m = st.mean(xs)
    s = st.stdev(xs) if len(xs) > 1 else 0.0
    return m, s


def build(out):
    sched = read_csv(os.path.join(EXP, "formal_schedule.csv"))
    ledger = read_csv(os.path.join(EXP, "formal_attempts.csv"))
    res = {r["run_id"]: r for r in read_csv(os.path.join(EXP, "results.csv"))}
    runs = []
    for L in ledger:
        r = res.get(L["run_id"])
        row = dict(run_id=L["run_id"], cell_id=L["cell_id"], set=L["set"], config=L["config"],
                   delay_ms=int(L["delay_ms"]), rep=int(L["rep"]), order=int(L["order"]),
                   validity_class=L["validity_class"])
        if r is None or L["validity_class"] not in ("VALID_NORMAL", "VALID_ANOMALOUS"):
            runs.append(row)
            continue
        adir = os.path.join(ATT, L["run_id"])
        d = jload(os.path.join(adir, "instr_dump.json"))
        w = trace_window(adir, d)
        # cross-check against the collector's own windowed counts (same rule, same window)
        assert w["win_n"] == int(r["window_sample_count"]), L["run_id"]
        assert w["win_app"] == int(r["window_mech_app_limited"]), L["run_id"]
        assert w["win_unsent"] == int(r["window_mech_unsent_pending"]), L["run_id"]
        pr = ping_probes(adir)
        row.update(
            goodput_mbps=float(r["goodput_window_mbps"]), goodput_bytes=int(r["goodput_window_bytes"]),
            zero_rows=int(r["goodput_window_zero_rows"]), whole_conn_mbps=float(r["ubuntu_avg_mbps"]),
            host_conn_s=float(r["host_conn_duration_s"]), guest_span_s=float(r["guest_span_s"]),
            span_ratio=float(r["guest_host_span_ratio"]), n8_verdict=r["n8_verdict"],
            n8_location=n8_location(r), measured_rtt_ms_registered=float(r["measured_rtt_ms"]),
            ping_probe_median_ms=st.median(pr[1:]) if len(pr) > 1 else float("nan"),
            ping_first_probe_ms=pr[0] if pr else float("nan"),
            dump_snd_queuelen_max=d["snd_queuelen_max"], dump_nrtx_max=d["nrtx_max"],
            dump_nrtx_nonzero=d["nrtx_nonzero_count"], dump_unsent_nonempty=d["unsent_nonempty_count"],
            dump_unsent_bytes_max=d["unsent_bytes_max"], dump_inflight_max=d["inflight_max"],
            dump_cwnd_min=d["cwnd_min"], qdisc_delta_packets=int(r["qdisc_delta_packets"]),
            stop_met_last=r["stop_met_last"])
        row.update(w)
        row.update(hostmon(adir))
        buf = BUF[row["config"]]
        rtt = row["ping_probe_median_ms"]
        row["buf_over_rtt_mbps"] = buf * 8 / (rtt / 1000.0) / 1e6
        row["goodput_over_buf_rtt"] = row["goodput_mbps"] / row["buf_over_rtt_mbps"]
        row["implied_cycle_ms"] = buf * 8 / (row["goodput_mbps"] * 1e6) * 1000.0
        runs.append(row)

    cells = []
    for cid in sorted({s["cell_id"] for s in sched}):
        slots = [s for s in sched if s["cell_id"] == cid]
        att = [r for r in runs if r["cell_id"] == cid]
        acc = [r for r in att if r["validity_class"] in ("VALID_NORMAL", "VALID_ANOMALOUS")]
        acc.sort(key=lambda r: r["rep"])
        n = len(acc)
        c = dict(cell_id=cid, set=slots[0]["set"], config=slots[0]["config"], delay_ms=int(slots[0]["delay_ms"]),
                 tcp_snd_buf=BUF[slots[0]["config"]], planned=6, attempts=len(att),
                 valid_normal=sum(r["validity_class"] == "VALID_NORMAL" for r in att),
                 valid_anomalous=sum(r["validity_class"] == "VALID_ANOMALOUS" for r in att),
                 invalid=sum(r["validity_class"] == "INVALID" for r in att), missing=6 - n, n=n)
        if n:
            g = [r["goodput_mbps"] for r in acc]
            m, s = mean_sd(g)
            c.update(goodput_runs=";".join("%.6f" % x for x in g), goodput_mean=m, goodput_sd=s,
                     goodput_cv_pct=100 * s / m if m else float("nan"), goodput_min=min(g), goodput_max=max(g),
                     goodput_hw95=T975[n - 1] * s / math.sqrt(n) if n > 1 else float("nan"),
                     goodput_quantum_mbps=c["tcp_snd_buf"] * 8 / 57 / 1e6)
            for k in ("app", "unsent", "ack"):
                v = [r["win_%s_pct" % k] for r in acc]
                mm, ss = mean_sd(v)
                hw = T975[n - 1] * ss / math.sqrt(n) if n > 1 else float("nan")
                c.update({"%s_pct_mean" % k: mm, "%s_pct_sd" % k: ss, "%s_pct_hw95" % k: hw,
                          "%s_precision_met" % k: ("yes" if hw <= 2.0 else "no"),
                          "%s_count_total" % k: sum(r["win_%s" % k] for r in acc),
                          "%s_pct_runs" % k: ";".join("%.3f" % x for x in v)})
            c["win_n_total"] = sum(r["win_n"] for r in acc)
            c["win_n_min"] = min(r["win_n"] for r in acc)
            for k in ("win_snd_buf_mean", "win_queuelen_mean", "win_cwnd_mean", "win_snd_wnd_mean",
                      "win_inflight_mean", "win_cwnd_lt_buf_pct", "win_snd_wnd_lt_buf_pct",
                      "win_inflight_eq_buf_pct", "win_snd_buf_ge_write_pct", "span_ratio",
                      "qemu_exec_ms_median", "goodput_over_buf_rtt", "implied_cycle_ms",
                      "ping_probe_median_ms", "measured_rtt_ms_registered", "whole_conn_mbps"):
                c[k + "_cellmean"] = st.mean(r[k] for r in acc)
            for k in ("win_queuelen_max", "dump_snd_queuelen_max", "win_inflight_max", "win_snd_buf_max",
                      "win_unsent_max", "dump_unsent_bytes_max", "dump_nrtx_max", "qemu_rundelay_ms_max"):
                c[k + "_cellmax"] = max(r[k] for r in acc)
            for k in ("win_cwnd_min", "win_snd_wnd_min", "win_inflight_min", "guest_span_s", "host_conn_s"):
                c[k + "_cellmin"] = min(r[k] for r in acc)
            c["guest_span_s_cellmax"] = max(r["guest_span_s"] for r in acc)
            c["win_unsent_nonzero_total"] = sum(r["win_unsent_nonzero"] for r in acc)
            c["dump_unsent_nonempty_total"] = sum(r["dump_unsent_nonempty"] for r in acc)
            c["pre_window_unsent_total"] = sum(r["pre_window_unsent_nonzero"] for r in acc)
            c["post_window_unsent_total"] = sum(r["post_window_unsent_nonzero"] for r in acc)
            c["last_pre_window_unsent_s_cellmax"] = max(r["last_pre_window_unsent_s"] for r in acc)
            c["dump_nrtx_nonzero_total"] = sum(r["dump_nrtx_nonzero"] for r in acc)
            c["zero_rows_total"] = sum(r["zero_rows"] for r in acc)
            c["hostmon_ts_gaps_total"] = sum(r["hostmon_ts_gaps"] for r in acc)
            c["n8_trailing_only"] = sum(r["n8_location"] == "trailing_bin_only" for r in acc)
            c["n8_interior"] = sum(r["n8_location"] == "interior" for r in acc)
        cells.append(c)
    os.makedirs(os.path.join(out, "figures"), exist_ok=True)
    keys = sorted({k for r in runs for k in r}, key=lambda k: (k not in ("run_id", "cell_id"), k))
    with open(os.path.join(out, "run_table.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, lineterminator="\n")
        w.writeheader()
        for r in sorted(runs, key=lambda r: r["order"]):
            w.writerow({k: (("%.6g" % v) if isinstance(v, float) else v) for k, v in r.items()})
    ck = list(cells[0].keys())
    for c in cells:
        for k in c:
            if k not in ck:
                ck.append(k)
    with open(os.path.join(out, "cell_summary.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ck, lineterminator="\n")
        w.writeheader()
        for c in cells:
            w.writerow({k: (("%.6g" % v) if isinstance(v, float) else v) for k, v in c.items()})
    return runs, cells


# ----------------------------------------------------------------------------
# Figures: hand-written SVG (no plotting dependency on this host). Categorical
# slots 1-3 of the dataviz reference palette (validated all-pairs, both modes);
# identity is also given by legend and direct labels, never colour alone.
# ----------------------------------------------------------------------------
STYLE = """<style>
.s{--bg:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--grid:#e4e3df;--c1:#2a78d6;--c2:#eb6834;--c3:#1baf7a}
@media (prefers-color-scheme: dark){.s{--bg:#1a1a19;--ink:#ffffff;--ink2:#c3c2b7;--grid:#3a3a37;--c1:#3987e5;--c2:#d95926;--c3:#199e70}}
.bg{fill:var(--bg)} text{font-family:system-ui,-apple-system,'Segoe UI',sans-serif;fill:var(--ink2);font-size:12px}
.t{fill:var(--ink);font-size:14px;font-weight:600} .ax{stroke:var(--ink2);stroke-width:1}
.g{stroke:var(--grid);stroke-width:1} .c1{fill:var(--c1)} .c2{fill:var(--c2)} .c3{fill:var(--c3)}
.k1{stroke:var(--c1)} .k2{stroke:var(--c2)} .k3{stroke:var(--c3)} .ref{stroke:var(--ink2);stroke-dasharray:3 3;stroke-width:1}
.pt{stroke:var(--bg);stroke-width:1.5} .mean{stroke-width:2.5}
</style>"""


def svg(w, h, body, title, desc):
    return ('<svg xmlns="http://www.w3.org/2000/svg" class="s" viewBox="0 0 %d %d" width="%d" height="%d" '
            'role="img" aria-labelledby="t d"><title id="t">%s</title><desc id="d">%s</desc>%s'
            '<rect class="bg" width="%d" height="%d" rx="4"/>%s</svg>\n'
            % (w, h, w, h, title, desc, STYLE, w, h, body))


def logy(v, lo, hi, y0, y1):
    return y1 - (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo)) * (y1 - y0)


def fig_dotplot(cells, runs, key, ylab, title, desc, fname, out, ylo, yhi, log=True, ref=None, note=None):
    W, H = 790, 420
    x0, x1, y0, y1 = 70, 600, 50, 360
    delays = [50, 100, 200, 500]
    lv = [("L0", "c1", "k1", "8196 B (L0)"), ("L1", "c2", "k2", "16384 B (L1)"), ("L2", "c3", "k3", "32768 B (L2)")]
    b = ['<text class="t" x="%d" y="28">%s</text>' % (x0, title)]
    Y = (lambda v: logy(v, ylo, yhi, y0, y1)) if log else (lambda v: y1 - (v - ylo) / (yhi - ylo) * (y1 - y0))
    ticks = [t for t in (0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50) if ylo <= t <= yhi] if log else \
        [ylo + i * (yhi - ylo) / 5 for i in range(6)]
    for t in ticks:
        yy = Y(t)
        b.append('<line class="g" x1="%d" x2="%d" y1="%.1f" y2="%.1f"/>' % (x0, x1, yy, yy))
        b.append('<text x="%d" y="%.1f" text-anchor="end">%s</text>' % (x0 - 6, yy + 4, ("%g" % t)))
    b.append('<line class="ax" x1="%d" x2="%d" y1="%d" y2="%d"/>' % (x0, x1, y1, y1))
    colw = (x1 - x0) / len(delays)
    for i, dl in enumerate(delays):
        cx = x0 + colw * (i + 0.5)
        b.append('<text x="%.1f" y="%d" text-anchor="middle">%d ms</text>' % (cx, y1 + 18, dl))
        for j, (lvl, cc, kk, _) in enumerate(lv):
            px = cx + (j - 1) * 26
            cid = "P1-%s-%03d" % (lvl, dl)
            rr = [r for r in runs if r["cell_id"] == cid and key in r]
            for k, r in enumerate(rr):
                jx = px + (k - 2.5) * 2.2
                b.append('<circle class="%s pt" cx="%.1f" cy="%.1f" r="4"><title>%s %s rep %d: %.4g</title></circle>'
                         % (cc, jx, Y(r[key]), r["run_id"], r["validity_class"], r["rep"], r[key]))
            if rr:
                m = st.mean(r[key] for r in rr)
                b.append('<line class="%s mean" x1="%.1f" x2="%.1f" y1="%.1f" y2="%.1f"><title>%s mean %.4g</title></line>'
                         % (kk, px - 9, px + 9, Y(m), Y(m), cid, m))
                if ref:
                    rv = ref(lvl, dl)
                    if ylo <= rv <= yhi:
                        b.append('<line class="ref" x1="%.1f" x2="%.1f" y1="%.1f" y2="%.1f"><title>reference %.4g</title></line>'
                                 % (px - 11, px + 11, Y(rv), Y(rv), rv))
    b.append('<text x="%d" y="%d" text-anchor="middle">configured added one-way delay (netem on the ACK path)</text>'
             % ((x0 + x1) / 2, y1 + 38))
    b.append('<text transform="translate(18,%d) rotate(-90)" text-anchor="middle">%s</text>' % ((y0 + y1) / 2, ylab))
    ly = 70
    for lvl, cc, kk, name in lv:
        b.append('<circle class="%s" cx="%d" cy="%d" r="5"/><text x="%d" y="%d">%s</text>' % (cc, x1 + 18, ly, x1 + 28, ly + 4, name))
        ly += 20
    b.append('<line class="ax mean" x1="%d" x2="%d" y1="%d" y2="%d"/><text x="%d" y="%d">mean of 6 runs</text>'
             % (x1 + 10, x1 + 26, ly, ly, x1 + 28, ly + 4))
    ly += 20
    if ref:
        b.append('<line class="ref" x1="%d" x2="%d" y1="%d" y2="%d"/><text x="%d" y="%d">TCP_SND_BUF/RTT</text>'
                 % (x1 + 10, x1 + 26, ly, ly, x1 + 28, ly + 4))
        b.append('<text x="%d" y="%d">(RTT = host ping)</text>' % (x1 + 28, ly + 18))
    if note:
        b.append('<text x="%d" y="%d">%s</text>' % (x0, H - 12, note))
    open(os.path.join(out, "figures", fname), "w").write(svg(W, H, "".join(b), title, desc))


def fig_pairs(groups, runs, key, ylab, title, desc, fname, out, ylo, yhi, note=None):
    """groups: [(label, [(cell_id, colourclass, name)])] side-by-side dot columns."""
    W, H = 640, 380
    x0, x1, y0, y1 = 70, 560, 50, 320
    b = ['<text class="t" x="%d" y="28">%s</text>' % (x0, title)]
    Y = lambda v: y1 - (v - ylo) / (yhi - ylo) * (y1 - y0)
    for i in range(6):
        t = ylo + i * (yhi - ylo) / 5
        b.append('<line class="g" x1="%d" x2="%d" y1="%.1f" y2="%.1f"/><text x="%d" y="%.1f" text-anchor="end">%.3g</text>'
                 % (x0, x1, Y(t), Y(t), x0 - 6, Y(t) + 4, t))
    b.append('<line class="ax" x1="%d" x2="%d" y1="%d" y2="%d"/>' % (x0, x1, y1, y1))
    colw = (x1 - x0) / len(groups)
    names = {}
    for i, (glab, members) in enumerate(groups):
        cx = x0 + colw * (i + 0.5)
        b.append('<text x="%.1f" y="%d" text-anchor="middle">%s</text>' % (cx, y1 + 18, glab))
        for j, (cid, cc, name) in enumerate(members):
            names[name] = cc
            px = cx + (j - (len(members) - 1) / 2) * 40
            rr = [r for r in runs if r["cell_id"] == cid and key in r]
            for k, r in enumerate(rr):
                b.append('<circle class="%s pt" cx="%.1f" cy="%.1f" r="4"><title>%s %s: %.4g</title></circle>'
                         % (cc, px + (k - 2.5) * 3, Y(r[key]), r["run_id"], r["validity_class"], r[key]))
            m = st.mean(r[key] for r in rr)
            b.append('<line class="k%s mean" x1="%.1f" x2="%.1f" y1="%.1f" y2="%.1f"/>' % (cc[-1], px - 12, px + 12, Y(m), Y(m)))
            b.append('<text x="%.1f" y="%d" text-anchor="middle">%s</text>' % (px, y1 + 34, name.split(" ")[0]))
    b.append('<text transform="translate(18,%d) rotate(-90)" text-anchor="middle">%s</text>' % ((y0 + y1) / 2, ylab))
    if note:
        b.append('<text x="%d" y="%d">%s</text>' % (x0, H - 10, note))
    open(os.path.join(out, "figures", fname), "w").write(svg(W, H, "".join(b), title, desc))


def tables(cells, runs, out):
    def f(v, p=4):
        return ("%." + str(p) + "f") % v if isinstance(v, float) else str(v)
    L = ["# Alpha formal results — generated tables",
         "",
         "Generated by `bsp/qemu-vexpress-a9/experiment/scripts/analyse_formal.py` from the committed",
         "ledger, collector rows and raw attempt files. Protocol `alpha-1`. Do not edit by hand.",
         "",
         "## Coverage per cell",
         "",
         "| Cell | Set | Config | Delay (ms) | Planned | Attempts | VALID_NORMAL | VALID_ANOMALOUS | INVALID | Missing |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for c in cells:
        L.append("| %s | %s | %s | %d | 6 | %d | %d | %d | %d | %d |" % (c["cell_id"], c["set"], c["config"], c["delay_ms"],
                 c["attempts"], c["valid_normal"], c["valid_anomalous"], c["invalid"], c["missing"]))
    L += ["", "## Primary goodput: host receiver bytes in [3,60) s × 8 / 57 s (Mbit/s, 10^6)", "",
          "Quantum = one `TCP_SND_BUF` per 57-s window (the metric's resolution when whole buffers are delivered per cycle).",
          "",
          "| Cell | n | mean | SD | CV % | min | max | 95% half-width | quantum | runs (rep 1..6) |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for c in cells:
        L.append("| %s | %d | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            c["cell_id"], c["n"], f(c["goodput_mean"]), f(c["goodput_sd"]), f(c["goodput_cv_pct"], 2),
            f(c["goodput_min"]), f(c["goodput_max"]), f(c["goodput_hw95"]), f(c["goodput_quantum_mbps"]),
            c["goodput_runs"].replace(";", ", ")))
    L += ["", "## Guest-window [3,60) sender-state fractions (per run, %; categories in classification order)", "",
          "Labels: A = byte space free (`mech_app_limited`), U = bytes exhausted, unsent queued (`mech_unsent_pending`),"
          " K = bytes exhausted, all sent (`mech_ack_pending`). Denominator = window samples.",
          "",
          "| Cell | samples (total; min/run) | A mean ± SD | A 95% hw | A ≤2pp | U count | U mean | K mean ± SD | K ≤2pp | A per run |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for c in cells:
        L.append("| %s | %d; %d | %.2f ± %.2f | %.2f | %s | %d | %.3f | %.2f ± %.2f | %s | %s |" % (
            c["cell_id"], c["win_n_total"], c["win_n_min"], c["app_pct_mean"], c["app_pct_sd"], c["app_pct_hw95"],
            c["app_precision_met"], c["unsent_count_total"], c["unsent_pct_mean"], c["ack_pct_mean"], c["ack_pct_sd"],
            c["ack_precision_met"], c["app_pct_runs"].replace(";", ", ")))
    L += ["", "## Sender-state summaries", "",
          "Window = guest [3,60) from the trace (20-ms samples). Whole-run = `instr_dump` accumulators (no discard).", "",
          "| Cell | snd_buf mean (win) | snd_buf ≥4096 % (win) | queuelen max (win / whole-run) | inflight mean / max (win) | inflight = TCP_SND_BUF % (win) | cwnd min / mean (win) | cwnd < TCP_SND_BUF % (win) | snd_wnd min (win) | unsent>0 samples (before window / window / after window; whole-run counter) | nrtx>0 samples (whole-run) |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in cells:
        L.append("| %s | %.0f | %.2f | %d / %d | %.0f / %d | %.1f | %d / %.0f | %.2f | %d | %d / %d / %d; %d | %d |" % (
            c["cell_id"], c["win_snd_buf_mean_cellmean"], c["win_snd_buf_ge_write_pct_cellmean"], c["win_queuelen_max_cellmax"],
            c["dump_snd_queuelen_max_cellmax"], c["win_inflight_mean_cellmean"], c["win_inflight_max_cellmax"],
            c["win_inflight_eq_buf_pct_cellmean"], c["win_cwnd_min_cellmin"], c["win_cwnd_mean_cellmean"],
            c["win_cwnd_lt_buf_pct_cellmean"], c["win_snd_wnd_min_cellmin"], c["pre_window_unsent_total"],
            c["win_unsent_nonzero_total"], c["post_window_unsent_total"], c["dump_unsent_nonempty_total"],
            c["dump_nrtx_nonzero_total"]))
    L += ["", "## Host-side reference (host quantities only) and coverage diagnostics", "",
          "`TCP_SND_BUF·8/RTT` uses the median of ping probes 2–10 before the transfer (probe 1 carries ARP; the registered"
          " `measured_rtt_ms` is the 10-probe average and is listed too). Implied cycle = `TCP_SND_BUF·8 / goodput`.", "",
          "| Cell | ping median (ms) | registered avg (ms) | goodput / (BUF/RTT) | implied cycle (ms) | guest span min–max (s) | guest/host span ratio | QEMU exec ms/s (median) | max QEMU run-delay (ms/s) | hostmon timestamp gaps | N8 flags: trailing-bin only / interior |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in cells:
        L.append("| %s | %.2f | %.2f | %.4f | %.2f | %.2f–%.2f | %.4f | %.0f | %.0f | %d | %d / %d |" % (
            c["cell_id"], c["ping_probe_median_ms_cellmean"], c["measured_rtt_ms_registered_cellmean"],
            c["goodput_over_buf_rtt_cellmean"], c["implied_cycle_ms_cellmean"], c["guest_span_s_cellmin"],
            c["guest_span_s_cellmax"], c["span_ratio_cellmean"], c["qemu_exec_ms_median_cellmean"],
            c["qemu_rundelay_ms_max_cellmax"], c["hostmon_ts_gaps_total"], c["n8_trailing_only"], c["n8_interior"]))
    open(os.path.join(out, "results_tables.md"), "w").write("\n".join(L) + "\n")


def main():
    out = OUT_DEFAULT
    if "--out" in sys.argv:
        out = sys.argv[sys.argv.index("--out") + 1]
    runs, cells = build(out)
    acc = [r for r in runs if r["validity_class"] in ("VALID_NORMAL", "VALID_ANOMALOUS")]
    ref = lambda lvl, dl: st.mean(r["buf_over_rtt_mbps"] for r in acc if r["cell_id"] == "P1-%s-%03d" % (lvl, dl))
    fig_dotplot(cells, acc, "goodput_mbps", "receiver goodput, host [3,60) s (Mbit/s, log)",
                "Goodput by send-buffer size and added delay (main grid)",
                "Six runs per cell as dots, cell mean as a bar, dashed reference TCP_SND_BUF/RTT.",
                "fig1_goodput_main.svg", os.path.join(out), 0.1, 10, True, ref,
                "Each dot = one accepted run (6 per cell). 500-ms cells: all runs equal (whole-buffer quantization).")
    fig_dotplot(cells, acc, "win_app_pct", "byte space free, % of guest-window samples",
                "Sampled state: share of samples with send-buffer byte space free",
                "Six runs per cell. The rest of each run's samples are 'bytes exhausted, all sent'.",
                "fig2_state_main.svg", os.path.join(out), 0, 8, False, None,
                "Remaining samples: 'bytes exhausted, all sent'. 'Bytes exhausted, unsent queued' = 0 in every window.")
    fig_pairs([("goodput", [("PC-L0-000", "c1", "L0 8196 B"), ("PC-L1-000", "c2", "L1 16384 B"),
                            ("PC-L2-000", "c3", "L2 32768 B")])], acc, "goodput_mbps",
              "receiver goodput, host [3,60) s (Mbit/s)", "Platform set: no added delay (0 ms)",
              "Goodput of the three buffer sizes with no netem qdisc.", "fig3_platform_goodput.svg", out, 25, 36,
              "Testbed only: QEMU on a 2-vCPU VirtualBox VM, not Cortex-A9 hardware.")
    fig_pairs([("50 ms", [("PN-STK-050", "c2", "STOCK 22/40"), ("PN-PIN-050", "c1", "PINNED 44/44")])],
              acc, "goodput_mbps", "receiver goodput, host [3,60) s (Mbit/s)",
              "Pinning control at 50 ms: STOCK vs PINNED (TCP_SND_BUF 8196)",
              "Six runs each. 500-ms pinning cells are identical by quantization and are tabulated instead.",
              "fig4_pinning_050.svg", out, 1.18, 1.26,
              "Queue/seg limits: STOCK 22/40, PINNED 44/44. Not an equivalence test.")
    tables(cells, runs, out)
    summ = dict(protocol_version="alpha-1", runs=len(runs), accepted=len(acc),
                classes={k: sum(1 for r in runs if r["validity_class"] == k) for k in
                         ("VALID_NORMAL", "VALID_ANOMALOUS", "INVALID", "ABORTED_PREMEASUREMENT")},
                cells=len(cells), cells_complete=sum(1 for c in cells if c["n"] == 6),
                unsent_pending_samples_all_windows=sum(r["win_unsent"] for r in acc),
                unsent_nonzero_samples_before_window=sum(r["pre_window_unsent_nonzero"] for r in acc),
                unsent_nonzero_samples_after_window=sum(r["post_window_unsent_nonzero"] for r in acc),
                latest_unsent_before_window_s=max(r["last_pre_window_unsent_s"] for r in acc),
                window_samples_all=sum(r["win_n"] for r in acc),
                n8_flags=dict(trailing_bin_only=sum(r.get("n8_location") == "trailing_bin_only" for r in acc),
                              interior=sum(r.get("n8_location") == "interior" for r in acc)),
                precision_objective_app=dict((c["cell_id"], c["app_precision_met"]) for c in cells),
                precision_objective_ack=dict((c["cell_id"], c["ack_precision_met"]) for c in cells))
    json.dump(summ, open(os.path.join(out, "summary.json"), "w"), indent=1)
    print(json.dumps(summ["classes"]), "cells complete:", summ["cells_complete"], "->", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
