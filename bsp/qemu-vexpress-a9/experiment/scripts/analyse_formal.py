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
Revision beta-1 (2026-11-30; descriptive only, no classification changes):
  - host telemetry: hostmon.py rows hold amounts accumulated over one
    observation interval, which is longer than 1 s when the monitor's loop ran
    late. Per-interval amounts and normalized rates (ms per wall second) are
    now reported separately; "timestamp gaps" are reported as late intervals
    and absent second stamps, not as missed samples;
  - precision objective: a category with zero variance across runs (all runs
    0) is "not_assessable", not "yes" (a degenerate t interval is not zero
    uncertainty);
  - whole-buffer quantization of the host window (per-second rows that are
    multiples of TCP_SND_BUF; at whole-buffer cells, the range of mean cycle
    lengths compatible with the observed buffer count);
  - overlap of N8-flagged and unflagged 5-s bins with late monitor intervals.
Usage: analyse_formal.py [--out DIR] [--dataset NAME]
  --dataset selects a dataset under docs/tfg_evidence/raw_logs/ (default
  formal_alpha, the archived alpha-1 campaign; a new dataset keeps its own
  ledger and collector rows in that directory and requires --out).
"""
import csv
import datetime
import json
import math
import os
import re
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import host_window  # noqa: E402
import interval_gate  # noqa: E402

EXP = os.path.dirname(HERE)
ROOT = os.path.abspath(os.path.join(EXP, "..", "..", ".."))
RAW = os.path.join(ROOT, "docs", "tfg_evidence", "raw_logs")
DATASET_DEFAULT = "formal_alpha"
ATT = os.path.join(RAW, DATASET_DEFAULT, "attempts")
LEDGER = os.path.join(EXP, "formal_attempts.csv")
RESULTS = os.path.join(EXP, "results.csv")
OUT_DEFAULT = os.path.join(ROOT, "docs", "tfg_alpha", "results")
# Host facts used only to express /proc/stat jiffies as a share of wall time
# (2-vCPU VM, `11` N11; USER_HZ from `getconf CLK_TCK`).
HOST_NCPU = 2
USER_HZ = 100
WIN_S = 57
PROTOCOL = "alpha-1"           # set in main() from the collector rows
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


def read_meta(adir):
    m = {}
    for line in open(os.path.join(adir, "meta.txt")):
        if "=" in line:
            k, v = line.rstrip("\n").split("=", 1)
            m[k] = v
    return m


def hostmon(adir, meta):
    """hostmon.py writes, per loop iteration, the change of cumulative /proc
    counters since the previous iteration. A row is therefore an amount per
    OBSERVATION INTERVAL. The loop aims at 1 s but an iteration that runs late
    simply covers a longer interval: no execution or wait time is lost, only
    time resolution. Interval length is known only from the integer `unix`
    stamps (truncated iteration start times, +-1 s per interval).
    Everything here is restricted to the TRANSFER PERIOD: rows whose interval
    lies between the attempt's `iperf -c` (meta client_cmd_unix) and its stop
    command (meta stop_cmd_unix), so idle monitor seconds before and after the
    transfer do not dilute the rates. Row i covers (u[i-1], u[i]]."""
    rows = read_csv(os.path.join(adir, "hostmon.csv"))
    u = [int(r["unix"]) for r in rows]
    lo, hi = int(float(meta["client_cmd_unix"])) + 1, int(float(meta["stop_cmd_unix"]))
    idx = [i for i in range(1, len(rows)) if u[i - 1] >= lo and u[i] <= hi]
    du = {i: u[i] - u[i - 1] for i in idx}
    ex = {i: float(rows[i]["qemu_exec_ms"]) for i in idx}
    rd = {i: float(rows[i]["qemu_rundelay_ms"]) for i in idx}
    span = float(sum(du.values()))
    jf = sum(sum(int(rows[i][k]) for k in ("cpu_user", "cpu_nice", "cpu_sys", "cpu_idle", "cpu_iowait", "cpu_irq",
                                           "cpu_softirq", "cpu_steal")) for i in idx)
    late = [(u[i - 1], u[i]) for i in range(1, len(rows)) if u[i] - u[i - 1] > 1]   # all, for bin overlap
    late_t = [i for i in idx if du[i] > 1]
    return dict(
        # as recorded: amounts per observation interval (not per second)
        qemu_exec_ms_per_interval_median=st.median(ex.values()), qemu_rundelay_ms_per_interval_max=max(rd.values()),
        # normalized: transfer-period total over the transfer-period wall span
        qemu_exec_ms_per_s=sum(ex.values()) / span, qemu_rundelay_ms_per_s=sum(rd.values()) / span,
        # interval-normalized peak (stamp resolution 1 s)
        qemu_rundelay_ms_per_s_peak=max(rd[i] / du[i] for i in idx),
        hostmon_span_s=span, hostmon_intervals=len(idx), hostmon_late_intervals=len(late_t),
        hostmon_absent_seconds=sum(du[i] - 1 for i in late_t), hostmon_max_interval_s=max(du.values()),
        hostmon_late_share=sum(du[i] for i in late_t) / span,
        procstat_accounted_frac=jf / float(HOST_NCPU * USER_HZ * span),
        _late_intervals=late)


def n8_bins(adir, r, late):
    """Host-clock only. Rebuilds the collector's N8 bins with its own code
    (interval_gate: 5-s bins of the per-second rows from t = 3 over the whole
    connection, the last bin possibly shorter) and asserts that the flagged
    bins equal the recorded ones. Reports the depth (% of run median) of
    INTERIOR flagged bins separately from the LAST bin, which contains the
    rows after the dual-clock stop (the trailing-bin artefact, `11` N16), and
    which bins overlap a late monitor interval. The connection origin in wall
    time comes from the first per-second row's print stamp (1-s resolution),
    so overlaps are approximate to +-1 s."""
    conns = interval_gate.load_connections(os.path.join(adir, "host_iperf.csv"))
    assert len(conns) == 1, adir
    rows = list(conns.values())[0]
    verdict, reason, d = interval_gate.gate(rows)
    kept = [x for x in rows if x[1] >= interval_gate.DEFAULT_DISCARD]
    B = interval_gate.DEFAULT_BIN
    bins = [(int(kept[i][1]), len(kept[i:i + B])) for i in range(0, len(kept), B)]
    assert len(bins) == d["n_bins"], adir
    pct = {t: p for _, t, _, p in d["depressed"]}
    m = re.search(r"bin_start_seconds=\[([0-9, ]+)\]", r["n8_reason"] or "")
    assert set(pct) == (set(int(x) for x in m.group(1).split(",")) if m else set()), adir
    first = next(l.strip().split(",") for l in open(os.path.join(adir, "host_iperf.csv"))
                 if len(l.strip().split(",")) >= 9)
    t0 = datetime.datetime.strptime(first[0], "%Y%m%d%H%M%S").timestamp() - float(first[6].split("-")[1])
    last = bins[-1][0]
    res = dict(n8_bins_total=len(bins), n8_bins_flagged=0, n8_bins_flagged_overlap_late=0, n8_bins_unflagged=0,
               n8_bins_unflagged_overlap_late=0, n8_flagged_interior=sum(1 for t in pct if t != last),
               n8_flagged_last_bin=int(last in pct),
               n8_interior_min_pct=min([p for t, p in pct.items() if t != last], default=float("nan")),
               n8_interior_max_pct=max([p for t, p in pct.items() if t != last], default=float("nan")),
               n8_location=("" if not pct else ("trailing_bin_only" if set(pct) == {last} else "interior")))
    for t, n in bins:
        ov = any(s < t0 + t + n and e > t0 + t for s, e in late)
        k = "flagged" if t in pct else "unflagged"
        res["n8_bins_" + k] += 1
        res["n8_bins_%s_overlap_late" % k] += int(ov)
    return res


def window_quantization(adir, buf):
    """Host [3,60) per-second rows: how many are whole multiples of
    TCP_SND_BUF, and how many buffers the window holds. When every row is a
    multiple and the window holds an integer N of buffers, delivery is
    visibly in whole buffers, and N buffers in a 57-s window are compatible
    with any mean cycle T with N-1 < 57/T < N+1, i.e. 57/(N+1) < T < 57/(N-1)."""
    normal, short, _ = host_window.parse(os.path.join(adir, "host_iperf.csv"))
    sec = {}
    for x in normal + short:
        if abs((x["b"] - x["a"]) - 1.0) <= host_window.TOL and 3 - host_window.TOL <= x["a"] < 60 - host_window.TOL:
            sec[int(round(x["a"]))] = x["bytes"]
    assert sorted(sec) == list(range(3, 60)), adir
    tot = sum(sec.values())
    mult = sum(1 for v in sec.values() if v % buf == 0)
    out = dict(win_rows_multiple_of_buf=mult, win_buffers=tot / float(buf),
               cycle_bound_lo_ms=float("nan"), cycle_bound_hi_ms=float("nan"))
    if mult == len(sec) and tot % buf == 0:
        n = tot // buf
        out["cycle_bound_lo_ms"] = WIN_S * 1000.0 / (n + 1)
        out["cycle_bound_hi_ms"] = WIN_S * 1000.0 / (n - 1)
    return out


def mean_sd(xs):
    m = st.mean(xs)
    s = st.stdev(xs) if len(xs) > 1 else 0.0
    return m, s


def build(out):
    sched = read_csv(os.path.join(EXP, "formal_schedule.csv"))
    ledger = read_csv(LEDGER)
    res = {r["run_id"]: r for r in read_csv(RESULTS)}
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
            measured_rtt_ms_registered=float(r["measured_rtt_ms"]),
            ping_probe_median_ms=st.median(pr[1:]) if len(pr) > 1 else float("nan"),
            ping_first_probe_ms=pr[0] if pr else float("nan"),
            dump_snd_queuelen_max=d["snd_queuelen_max"], dump_nrtx_max=d["nrtx_max"],
            dump_nrtx_nonzero=d["nrtx_nonzero_count"], dump_unsent_nonempty=d["unsent_nonempty_count"],
            dump_unsent_bytes_max=d["unsent_bytes_max"], dump_inflight_max=d["inflight_max"],
            dump_cwnd_min=d["cwnd_min"], qdisc_delta_packets=int(r["qdisc_delta_packets"]),
            stop_met_last=r["stop_met_last"])
        row.update(w)
        hm = hostmon(adir, read_meta(adir))
        late = hm.pop("_late_intervals")
        row.update(hm)
        row.update(n8_bins(adir, r, late))
        buf = BUF[row["config"]]
        row.update(window_quantization(adir, buf))
        assert row["win_buffers"] * buf == row["goodput_bytes"], L["run_id"]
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
                # identical values in every run (here: all zero) give a degenerate
                # zero-width t interval; that is not zero uncertainty
                pm = "not_assessable" if (n < 2 or ss == 0.0) else ("yes" if hw <= 2.0 else "no")
                c.update({"%s_pct_mean" % k: mm, "%s_pct_sd" % k: ss, "%s_pct_hw95" % k: hw,
                          "%s_precision_met" % k: pm,
                          "%s_count_total" % k: sum(r["win_%s" % k] for r in acc),
                          "%s_pct_runs" % k: ";".join("%.3f" % x for x in v)})
            c["win_n_total"] = sum(r["win_n"] for r in acc)
            c["win_n_min"] = min(r["win_n"] for r in acc)
            for k in ("win_snd_buf_mean", "win_queuelen_mean", "win_cwnd_mean", "win_snd_wnd_mean",
                      "win_inflight_mean", "win_cwnd_lt_buf_pct", "win_snd_wnd_lt_buf_pct",
                      "win_inflight_eq_buf_pct", "win_snd_buf_ge_write_pct", "span_ratio",
                      "qemu_exec_ms_per_s", "qemu_exec_ms_per_interval_median", "qemu_rundelay_ms_per_s",
                      "goodput_over_buf_rtt", "implied_cycle_ms",
                      "ping_probe_median_ms", "measured_rtt_ms_registered", "whole_conn_mbps"):
                c[k + "_cellmean"] = st.mean(r[k] for r in acc)
            for k in ("win_queuelen_max", "dump_snd_queuelen_max", "win_inflight_max", "win_snd_buf_max",
                      "win_unsent_max", "dump_unsent_bytes_max", "dump_nrtx_max",
                      "qemu_rundelay_ms_per_interval_max", "qemu_rundelay_ms_per_s_peak", "hostmon_max_interval_s",
                      "hostmon_late_intervals", "hostmon_absent_seconds", "hostmon_late_share",
                      "qemu_exec_ms_per_s", "qemu_exec_ms_per_interval_median", "qemu_rundelay_ms_per_s",
                      "procstat_accounted_frac", "win_rows_multiple_of_buf", "goodput_over_buf_rtt",
                      "implied_cycle_ms", "cycle_bound_hi_ms", "win_buffers"):
                c[k + "_cellmax"] = max(r[k] for r in acc)
            for k in ("win_cwnd_min", "win_snd_wnd_min", "win_inflight_min", "guest_span_s", "host_conn_s",
                      "hostmon_late_intervals", "hostmon_absent_seconds", "hostmon_late_share",
                      "qemu_exec_ms_per_s", "qemu_exec_ms_per_interval_median", "qemu_rundelay_ms_per_s",
                      "qemu_rundelay_ms_per_s_peak", "qemu_rundelay_ms_per_interval_max",
                      "procstat_accounted_frac", "win_rows_multiple_of_buf", "goodput_over_buf_rtt",
                      "implied_cycle_ms", "cycle_bound_lo_ms", "win_buffers"):
                c[k + "_cellmin"] = min(r[k] for r in acc)
            for k in ("n8_bins_flagged", "n8_bins_flagged_overlap_late", "n8_bins_unflagged",
                      "n8_bins_unflagged_overlap_late", "n8_flagged_interior", "n8_flagged_last_bin"):
                c[k + "_total"] = sum(r[k] for r in acc)
            ip = [r[k] for r in acc for k in ("n8_interior_min_pct", "n8_interior_max_pct")
                  if not math.isnan(r[k])]
            c["n8_interior_pct_min"] = min(ip) if ip else float("nan")
            c["n8_interior_pct_max"] = max(ip) if ip else float("nan")
            c["guest_span_s_cellmax"] = max(r["guest_span_s"] for r in acc)
            c["win_unsent_nonzero_total"] = sum(r["win_unsent_nonzero"] for r in acc)
            c["dump_unsent_nonempty_total"] = sum(r["dump_unsent_nonempty"] for r in acc)
            c["pre_window_unsent_total"] = sum(r["pre_window_unsent_nonzero"] for r in acc)
            c["post_window_unsent_total"] = sum(r["post_window_unsent_nonzero"] for r in acc)
            c["last_pre_window_unsent_s_cellmax"] = max(r["last_pre_window_unsent_s"] for r in acc)
            c["dump_nrtx_nonzero_total"] = sum(r["dump_nrtx_nonzero"] for r in acc)
            c["zero_rows_total"] = sum(r["zero_rows"] for r in acc)
            c["hostmon_late_intervals_total"] = sum(r["hostmon_late_intervals"] for r in acc)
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
# Colours are CONCRETE values, not CSS custom properties: non-browser renderers
# (cairosvg, PDF converters) ignore var(), which rendered the beta-0 figures
# solid black outside a browser. Light (print) values are the default; the
# dark-mode block only changes them where prefers-color-scheme is honoured.
# ----------------------------------------------------------------------------
STYLE = """<style>
.bg{fill:#fcfcfb} text{font-family:'DejaVu Sans',system-ui,-apple-system,'Segoe UI',sans-serif;fill:#52514e;font-size:12px}
.t{fill:#0b0b0b;font-size:14px;font-weight:600} .ax{stroke:#52514e;stroke-width:1}
.g{stroke:#e4e3df;stroke-width:1} .c1{fill:#2a78d6} .c2{fill:#eb6834} .c3{fill:#1baf7a}
.k1{stroke:#2a78d6} .k2{stroke:#eb6834} .k3{stroke:#1baf7a} .ref{stroke:#52514e;stroke-dasharray:3 3;stroke-width:1}
.pt{stroke:#fcfcfb;stroke-width:1.5} .mean{stroke-width:2.5}
@media (prefers-color-scheme: dark){.bg{fill:#1a1a19} text{fill:#c3c2b7} .t{fill:#ffffff} .ax{stroke:#c3c2b7}
.g{stroke:#3a3a37} .c1{fill:#3987e5} .c2{fill:#d95926} .c3{fill:#199e70} .k1{stroke:#3987e5} .k2{stroke:#d95926}
.k3{stroke:#199e70} .ref{stroke:#c3c2b7} .pt{stroke:#1a1a19}}
</style>"""


def svg(w, h, body, title, desc):
    return ('<svg xmlns="http://www.w3.org/2000/svg" class="s" viewBox="0 0 %d %d" width="%d" height="%d" '
            'role="img" aria-labelledby="t d"><title id="t">%s</title><desc id="d">%s</desc>%s'
            '<rect class="bg" width="%d" height="%d" rx="4"/>%s</svg>\n'
            % (w, h, w, h, title, desc, STYLE, w, h, body))


def logy(v, lo, hi, y0, y1):
    return y1 - (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo)) * (y1 - y0)


def fig_dotplot(cells, runs, key, ylab, title, desc, fname, out, ylo, yhi, log=True, ref=None, note=None,
                lin_ticks=None):
    W, H = 790, 445
    x0, x1, y0, y1 = 70, 600, 50, 360
    delays = [50, 100, 200, 500]
    lv = [("L0", "c1", "k1", "8196 B (L0)"), ("L1", "c2", "k2", "16384 B (L1)"), ("L2", "c3", "k3", "32768 B (L2)")]
    b = ['<text class="t" x="%d" y="28">%s</text>' % (x0, title)]
    Y = (lambda v: logy(v, ylo, yhi, y0, y1)) if log else (lambda v: y1 - (v - ylo) / (yhi - ylo) * (y1 - y0))
    ticks = [t for t in (0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50) if ylo <= t <= yhi] if log else \
        (lin_ticks or [ylo + i * (yhi - ylo) / 5 for i in range(6)])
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
                jx = px + (k - 2.5) * 3.0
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


def fig_pairs(groups, runs, key, ylab, title, desc, fname, out, ylo, yhi, note=None, ticks=None, tfmt="%g"):
    """groups: [(label, [(cell_id, colourclass, name)])] side-by-side dot columns.
    ticks: explicit tick values (labels printed with tfmt, so no label is a
    rounded version of a different gridline value)."""
    W, H = 640, 380
    x0, x1, y0, y1 = 70, 560, 50, 320
    b = ['<text class="t" x="%d" y="28">%s</text>' % (x0, title)]
    Y = lambda v: y1 - (v - ylo) / (yhi - ylo) * (y1 - y0)
    for t in (ticks or [ylo + i * (yhi - ylo) / 5 for i in range(6)]):
        b.append('<line class="g" x1="%d" x2="%d" y1="%.1f" y2="%.1f"/><text x="%d" y="%.1f" text-anchor="end">%s</text>'
                 % (x0, x1, Y(t), Y(t), x0 - 6, Y(t) + 4, tfmt % t))
    b.append('<line class="ax" x1="%d" x2="%d" y1="%d" y2="%d"/>' % (x0, x1, y1, y1))
    colw = (x1 - x0) / len(groups)
    names = {}
    for i, (glab, members) in enumerate(groups):
        cx = x0 + colw * (i + 0.5)
        b.append('<text x="%.1f" y="%d" text-anchor="middle">%s</text>' % (cx, y1 + 18, glab))
        for j, (cid, cc, name) in enumerate(members):
            names[name] = cc
            px = cx + (j - (len(members) - 1) / 2) * 90
            rr = [r for r in runs if r["cell_id"] == cid and key in r]
            for k, r in enumerate(rr):
                b.append('<circle class="%s pt" cx="%.1f" cy="%.1f" r="4"><title>%s %s: %.4g</title></circle>'
                         % (cc, px + (k - 2.5) * 5, Y(r[key]), r["run_id"], r["validity_class"], r[key]))
            m = st.mean(r[key] for r in rr)
            b.append('<line class="k%s mean" x1="%.1f" x2="%.1f" y1="%.1f" y2="%.1f"/>' % (cc[-1], px - 18, px + 18, Y(m), Y(m)))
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
         "ledger, collector rows and raw attempt files. Protocol `%s`. Do not edit by hand." % PROTOCOL,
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
          " K = bytes exhausted, all sent (`mech_ack_pending`). Denominator = window samples. Precision objective:"
          " 95 % t half-width ≤ 2 pp; `not_assessable` where every run has the same value (zero variance gives a"
          " degenerate zero-width interval, which is not zero uncertainty).",
          "",
          "| Cell | samples (total; min/run) | A mean ± SD | A 95% hw | A ≤2pp | U count | U mean | U ≤2pp | K mean ± SD | K ≤2pp | A per run |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in cells:
        L.append("| %s | %d; %d | %.2f ± %.2f | %.2f | %s | %d | %.3f | %s | %.2f ± %.2f | %s | %s |" % (
            c["cell_id"], c["win_n_total"], c["win_n_min"], c["app_pct_mean"], c["app_pct_sd"], c["app_pct_hw95"],
            c["app_precision_met"], c["unsent_count_total"], c["unsent_pct_mean"], c["unsent_precision_met"],
            c["ack_pct_mean"], c["ack_pct_sd"], c["ack_precision_met"], c["app_pct_runs"].replace(";", ", ")))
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
          " `measured_rtt_ms` is the 10-probe average and is listed too). Implied cycle = `TCP_SND_BUF·8 / goodput`"
          " (mean time per delivered buffer, if one buffer is delivered per cycle). Ratio and cycle: cell mean, then"
          " per-run range.", "",
          "| Cell | ping median (ms) | registered avg (ms) | goodput / (BUF/RTT): mean (min–max) | implied cycle ms: mean (min–max) | guest span min–max (s) | guest/host span ratio | N8 flags: trailing-bin only / interior |",
          "|---|---|---|---|---|---|---|---|"]
    for c in cells:
        L.append("| %s | %.2f | %.2f | %.4f (%.4f–%.4f) | %.2f (%.2f–%.2f) | %.2f–%.2f | %.4f | %d / %d |" % (
            c["cell_id"], c["ping_probe_median_ms_cellmean"], c["measured_rtt_ms_registered_cellmean"],
            c["goodput_over_buf_rtt_cellmean"], c["goodput_over_buf_rtt_cellmin"], c["goodput_over_buf_rtt_cellmax"],
            c["implied_cycle_ms_cellmean"], c["implied_cycle_ms_cellmin"], c["implied_cycle_ms_cellmax"],
            c["guest_span_s_cellmin"], c["guest_span_s_cellmax"], c["span_ratio_cellmean"],
            c["n8_trailing_only"], c["n8_interior"]))
    L += ["", "## Whole-buffer quantization of the host window", "",
          "Per-second rows in [3,60) that are exact multiples of `TCP_SND_BUF`, and the number of buffers N the window"
          " holds (window bytes / `TCP_SND_BUF`). Where every row is a multiple and N is an integer, N buffers in 57 s"
          " are compatible with any mean cycle T with 57/(N+1) < T < 57/(N−1); the bounds are listed for those cells.", "",
          "| Cell | rows that are multiples of TCP_SND_BUF (of 57, min–max) | buffers in window (min–max) | mean cycle compatible with N (ms) |",
          "|---|---|---|---|"]
    for c in cells:
        cb = ("%.1f–%.1f" % (c["cycle_bound_lo_ms_cellmin"], c["cycle_bound_hi_ms_cellmax"])
              if c["win_rows_multiple_of_buf_cellmin"] == 57 and not math.isnan(c["cycle_bound_lo_ms_cellmin"]) else "—")
        L.append("| %s | %d–%d | %.1f–%.1f | %s |" % (
            c["cell_id"], c["win_rows_multiple_of_buf_cellmin"], c["win_rows_multiple_of_buf_cellmax"],
            c["win_buffers_cellmin"], c["win_buffers_cellmax"], cb))
    L += ["", "## Host telemetry (hostmon.py, 1-s loop; the Ubuntu VM's own accounting)", "",
          "A hostmon row is the change of cumulative counters since the previous row, i.e. an amount per OBSERVATION"
          " INTERVAL. The loop aims at 1 s; an iteration that runs late covers a longer interval (no time is lost, only"
          " resolution). Late intervals = stamp difference > 1 s; absent stamps = whole seconds with no row. Normalized"
          " rate = run total / monitored wall span. Peak = max over intervals of amount / stamp difference (1-s stamp"
          " resolution). Everything is restricted to the transfer period (rows between `iperf -c` and the stop command)."
          " QEMU figures are summed over all QEMU threads. /proc/stat accounted = jiffies of all CPU states"
          " / (2 vCPU × 100 Hz × span). All ranges are per-run min–max within the cell.", "",
          "| Cell | late intervals | absent stamps | longest interval (s) | late share of span | QEMU exec, per-interval median (ms/interval) | QEMU exec, normalized (ms/s) | QEMU run-delay, per-interval max (ms/interval) | QEMU run-delay, peak (ms/s) | QEMU run-delay, normalized (ms/s) | /proc/stat accounted |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in cells:
        L.append("| %s | %d–%d | %d–%d | %d | %.2f–%.2f | %.0f–%.0f | %.0f–%.0f | %.0f–%.0f | %.0f–%.0f | %.0f–%.0f | %.2f–%.2f |" % (
            c["cell_id"], c["hostmon_late_intervals_cellmin"], c["hostmon_late_intervals_cellmax"],
            c["hostmon_absent_seconds_cellmin"], c["hostmon_absent_seconds_cellmax"], c["hostmon_max_interval_s_cellmax"],
            c["hostmon_late_share_cellmin"], c["hostmon_late_share_cellmax"],
            c["qemu_exec_ms_per_interval_median_cellmin"], c["qemu_exec_ms_per_interval_median_cellmax"],
            c["qemu_exec_ms_per_s_cellmin"], c["qemu_exec_ms_per_s_cellmax"],
            c["qemu_rundelay_ms_per_interval_max_cellmin"], c["qemu_rundelay_ms_per_interval_max_cellmax"],
            c["qemu_rundelay_ms_per_s_peak_cellmin"], c["qemu_rundelay_ms_per_s_peak_cellmax"],
            c["qemu_rundelay_ms_per_s_cellmin"], c["qemu_rundelay_ms_per_s_cellmax"],
            c["procstat_accounted_frac_cellmin"], c["procstat_accounted_frac_cellmax"]))
    L += ["", "## N8 bins (the collector's own binning, `interval_gate.py`)", "",
          "Flagged bins split into interior bins and the connection's LAST bin, which holds the rows after the"
          " dual-clock stop (trailing-bin artefact, `11` N16). Depth = bin mean as % of the run median. Overlap = bins"
          " overlapping a late monitor interval anywhere in the monitored span (host wall clock, ±1 s).", "",
          "| Cell | flagged runs | flagged bins: interior / last bin | interior depth (% of median) | flagged bins overlapping late / flagged | unflagged bins overlapping late / unflagged |",
          "|---|---|---|---|---|---|"]
    for c in cells:
        if c["n8_bins_flagged_total"] or c["hostmon_late_intervals_total"]:
            dep = ("%.1f–%.1f" % (c["n8_interior_pct_min"], c["n8_interior_pct_max"])
                   if not math.isnan(c["n8_interior_pct_min"]) else "—")
            L.append("| %s | %d | %d / %d | %s | %d / %d | %d / %d |" % (
                c["cell_id"], c["n8_trailing_only"] + c["n8_interior"], c["n8_flagged_interior_total"],
                c["n8_flagged_last_bin_total"], dep, c["n8_bins_flagged_overlap_late_total"], c["n8_bins_flagged_total"],
                c["n8_bins_unflagged_overlap_late_total"], c["n8_bins_unflagged_total"]))
    open(os.path.join(out, "results_tables.md"), "w").write("\n".join(L) + "\n")


def main():
    global ATT, LEDGER, RESULTS
    out = OUT_DEFAULT
    if "--out" in sys.argv:
        out = sys.argv[sys.argv.index("--out") + 1]
    dataset = DATASET_DEFAULT
    if "--dataset" in sys.argv:
        dataset = sys.argv[sys.argv.index("--dataset") + 1]
    if dataset != DATASET_DEFAULT:
        # a newly collected dataset keeps its ledger and collector rows next to
        # its attempts (formal_lib.sh FX_DATASET); never mixed with alpha-1
        if "--out" not in sys.argv:
            print("--dataset %s requires --out (docs/tfg_alpha/results is the alpha-1 analysis)" % dataset)
            return 2
        ATT = os.path.join(RAW, dataset, "attempts")
        LEDGER = os.path.join(RAW, dataset, "formal_attempts.csv")
        RESULTS = os.path.join(RAW, dataset, "results.csv")
    global PROTOCOL
    PROTOCOL = ",".join(sorted({r["protocol_version"] for r in read_csv(RESULTS)})) or "unknown"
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
                "Rest: 'bytes exhausted, all sent'. 'Unsent queued' was seen in no window sample (20-ms sampling).",
                lin_ticks=[0, 2, 4, 6, 8])
    fig_pairs([("no added delay (0 ms)", [("PC-L0-000", "c1", "L0 8196 B"), ("PC-L1-000", "c2", "L1 16384 B"),
                            ("PC-L2-000", "c3", "L2 32768 B")])], acc, "goodput_mbps",
              "receiver goodput, host [3,60) s (Mbit/s)", "Platform set: no added delay (0 ms)",
              "Goodput of the three buffer sizes with no netem qdisc.", "fig3_platform_goodput.svg", out, 26, 36,
              "Testbed only: QEMU on a 2-vCPU VirtualBox VM, not Cortex-A9 hardware.", ticks=[26, 28, 30, 32, 34, 36])
    fig_pairs([("50 ms", [("PN-STK-050", "c2", "STOCK 22/40"), ("PN-PIN-050", "c1", "PINNED 44/44")])],
              acc, "goodput_mbps", "receiver goodput, host [3,60) s (Mbit/s)",
              "Pinning control at 50 ms: STOCK vs PINNED (TCP_SND_BUF 8196)",
              "Six runs each. 500-ms pinning cells are identical by quantization and are tabulated instead.",
              "fig4_pinning_050.svg", out, 1.18, 1.26,
              "Queue/seg limits: STOCK 22/40, PINNED 44/44. Not an equivalence test.",
              ticks=[1.18, 1.20, 1.22, 1.24, 1.26], tfmt="%.2f")
    tables(cells, runs, out)
    pc = [r for r in acc if r["set"] == "platform"]
    oth = [r for r in acc if r["set"] != "platform"]
    mg = [r for r in acc if r["set"] == "main"]
    rng = lambda rr, k: [round(min(r[k] for r in rr), 3), round(max(r[k] for r in rr), 3)]
    summ = dict(protocol_version=PROTOCOL, dataset=dataset, runs=len(runs), accepted=len(acc),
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
                precision_objective_ack=dict((c["cell_id"], c["ack_precision_met"]) for c in cells),
                precision_objective_unsent=dict((c["cell_id"], c["unsent_precision_met"]) for c in cells),
                host_telemetry=dict(
                    platform=dict(qemu_exec_ms_per_s=rng(pc, "qemu_exec_ms_per_s"),
                                  qemu_exec_ms_per_interval_median=rng(pc, "qemu_exec_ms_per_interval_median"),
                                  qemu_rundelay_ms_per_s=rng(pc, "qemu_rundelay_ms_per_s"),
                                  qemu_rundelay_ms_per_s_peak=rng(pc, "qemu_rundelay_ms_per_s_peak"),
                                  qemu_rundelay_ms_per_interval_max=rng(pc, "qemu_rundelay_ms_per_interval_max"),
                                  late_intervals=rng(pc, "hostmon_late_intervals"),
                                  absent_seconds=rng(pc, "hostmon_absent_seconds"),
                                  longest_interval_s=rng(pc, "hostmon_max_interval_s"),
                                  late_share=rng(pc, "hostmon_late_share"),
                                  procstat_accounted_frac=rng(pc, "procstat_accounted_frac")),
                    main=dict(qemu_exec_ms_per_s=rng(mg, "qemu_exec_ms_per_s"),
                              qemu_rundelay_ms_per_s_peak=rng(mg, "qemu_rundelay_ms_per_s_peak"),
                              qemu_rundelay_ms_per_interval_max=rng(mg, "qemu_rundelay_ms_per_interval_max")),
                    main_and_pinning=dict(qemu_exec_ms_per_s=rng(oth, "qemu_exec_ms_per_s"),
                                          qemu_rundelay_ms_per_s_peak=rng(oth, "qemu_rundelay_ms_per_s_peak"),
                                          runs_with_late_interval=sum(1 for r in oth if r["hostmon_late_intervals"]),
                                          longest_interval_s=max(r["hostmon_max_interval_s"] for r in oth),
                                          procstat_accounted_frac=rng(oth, "procstat_accounted_frac")),
                    n8_bins_platform=dict(flagged_interior=sum(r["n8_flagged_interior"] for r in pc),
                                          flagged_last_bin=sum(r["n8_flagged_last_bin"] for r in pc),
                                          runs_with_interior_flag=sum(1 for r in pc if r["n8_flagged_interior"]),
                                          interior_depth_pct=[round(min(x for r in pc for x in (r["n8_interior_min_pct"],)
                                                                        if not math.isnan(x)), 1),
                                                              round(max(x for r in pc for x in (r["n8_interior_max_pct"],)
                                                                        if not math.isnan(x)), 1)],
                                          flagged=sum(r["n8_bins_flagged"] for r in pc),
                                          flagged_overlap_late=sum(r["n8_bins_flagged_overlap_late"] for r in pc),
                                          unflagged=sum(r["n8_bins_unflagged"] for r in pc),
                                          unflagged_overlap_late=sum(r["n8_bins_unflagged_overlap_late"] for r in pc))),
                whole_buffer_cells=sorted(c["cell_id"] for c in cells if c["win_rows_multiple_of_buf_cellmin"] == 57),
                main_grid_ratio_by_delay=dict(("%d" % d, rng([r for r in acc if r["set"] == "main" and r["delay_ms"] == d],
                                                             "goodput_over_buf_rtt")) for d in (50, 100, 200, 500)),
                main_grid_cycle_excess_ms_by_delay=dict(
                    ("%d" % d, [round(min(r["implied_cycle_ms"] - r["ping_probe_median_ms"] for r in acc
                                          if r["set"] == "main" and r["delay_ms"] == d), 2),
                                round(max(r["implied_cycle_ms"] - r["ping_probe_median_ms"] for r in acc
                                          if r["set"] == "main" and r["delay_ms"] == d), 2)]) for d in (50, 100, 200, 500)))
    json.dump(summ, open(os.path.join(out, "summary.json"), "w"), indent=1)
    print(json.dumps(summ["classes"]), "cells complete:", summ["cells_complete"], "->", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
