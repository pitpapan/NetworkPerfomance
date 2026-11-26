#!/usr/bin/env python3
"""
Validity gate for ONE exploratory queue-count pilot attempt.

Usage: gate_attempt.py <attempt_dir> [--write]   (--write saves gate.json)
       gate_attempt.py selftest

Reads only the attempt's raw artefacts (written by run_attempt.sh and
parse_console.py). Classifies the attempt as
  VALID_NORMAL | VALID_ANOMALOUS | INVALID | ABORTED_PREMEASUREMENT
using
  (a) the formal per-run criteria of experiment/scripts/collect_run_meta.sh
      (run_id match, sample_count>0, bounds, stale_count, timing drift
      GATE_DRIFT_FRAC=0.005 / GATE_GAP_FACTOR=2, trace completeness and the
      discard-windowed evidence via compute_discard_windowed_mechfrac.py, the
      N8 interval gate via interval_gate.py with its documented settings,
      netem delay, qdisc drops/overlimits, abnormal termination, boot banner),
      re-implemented here only because collect_run_meta.sh writes the FORMAL
      results.csv and looks configs up in run_matrix.csv; the two helper
      scripts are called unmodified;
  (b) the pilot's pre-registered additional checks (protocol.md "Validity"):
      N19 guest-span, host duration, single connection, self-test, image hash,
      TCP_NODELAY, actual write size, diagnostic/sampler alignment, detach.
It computes no outcome metric and applies no outcome threshold.
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
QP_DIR = os.path.dirname(HERE)
BSP = os.path.abspath(os.path.join(QP_DIR, "..", "..", ".."))
FORMAL = os.path.join(BSP, "experiment", "scripts")
RAW = os.path.abspath(os.path.join(BSP, "..", "..", "docs", "tfg_evidence", "raw_logs", "queue_count_pilot"))
sys.path.insert(0, HERE)
sys.path.insert(0, FORMAL)
import parse_console  # noqa: E402

GATE_DRIFT_FRAC = 0.005
GATE_GAP_FACTOR = 2
DISCARD_S = 3
DURATION_S = 60
N8_BIN, N8_BAND, N8_ALLOW = 5, 0.80, 0
MIN_SPAN_S = 59.0        # pilot N19 rule (protocol.md), not a formal decision
MIN_HOST_DURATION_S = 59.0


def read_meta(path):
    m = {}
    if os.path.exists(path):
        for line in open(path):
            if "=" in line:
                k, v = line.rstrip("\n").split("=", 1)
                m[k] = v          # last value wins (measurement_started 0 -> 1)
    return m


def jload(path):
    if not os.path.exists(path):
        return None
    try:
        return json.loads(open(path).read())
    except ValueError:
        return None


QDISC_RE = re.compile(r"Sent (\d+) bytes (\d+) pkt \(dropped (\d+), overlimits (\d+) requeues (\d+)\)")


def qdisc_counts(path):
    if not os.path.exists(path):
        return None
    m = QDISC_RE.search(open(path).read())
    return tuple(int(x) for x in m.groups()) if m else None


def host_connections(csv):
    """Per-connection per-second rows (interval_gate.load_connections) plus
    summary rows (interval length > 1.6 s)."""
    import interval_gate
    warn = {}
    conns = interval_gate.load_connections(csv, warn)
    summaries = {}
    for line in open(csv):
        f = line.strip().split(",")
        if len(f) >= 9:
            try:
                a, b = [float(x) for x in f[6].split("-")]
                by, bps = int(f[7]), int(f[8])
            except ValueError:
                continue
            if b - a > 1.6:
                summaries[f[2]] = dict(start=a, end=b, bytes=by, bps=bps)
    return conns, summaries, warn


class Gate:
    def __init__(self):
        self.invalid = []
        self.anomalies = []
        self.checks = []

    def check(self, name, ok, detail="", kind="invalid"):
        self.checks.append(dict(name=name, ok=bool(ok), detail=str(detail)))
        if not ok:
            (self.invalid if kind == "invalid" else self.anomalies).append("%s: %s" % (name, detail))


def gate_attempt(adir):
    meta = read_meta(os.path.join(adir, "meta.txt"))
    rid = meta.get("run_id", os.path.basename(adir.rstrip("/")))
    g = Gate()
    res = dict(run_id=rid, kind=meta.get("kind"), image=meta.get("image"),
               outcome=meta.get("outcome", "UNKNOWN"))
    if meta.get("measurement_started") != "1":
        res.update(validity_class="ABORTED_PREMEASUREMENT", invalid_reasons=[
            "aborted before iperf -c was issued (outcome=%s)" % res["outcome"]], anomalies=[], checks=[])
        return res
    if meta.get("outcome") != "COMPLETED":
        g.check("harness_completed", False, "outcome=%s exit=%s" % (meta.get("outcome"), meta.get("harness_exit_code")))

    wb = int(meta.get("write_bytes", 0))
    q = int(meta.get("tcp_snd_queuelen", 0))
    seg = int(meta.get("memp_num_tcp_seg", 0))
    sndbuf = int(meta.get("tcp_snd_buf", 0))
    wnd = int(meta.get("tcp_wnd", 0))
    delay = meta.get("netem_delay_ms", "100")

    # ---- image identity -------------------------------------------------
    rec = os.path.join(RAW, "builds", meta.get("image", "?"), "sha256.txt")
    want = None
    if os.path.exists(rec):
        mm = re.search(r"^archived_elf_sha256=(\S+)", open(rec).read(), re.M)
        want = mm.group(1) if mm else None
    g.check("image_sha256_matches_build_record", want is not None and meta.get("image_sha256") == want,
            "meta=%s build=%s" % (meta.get("image_sha256"), want))

    # ---- boot banner / self-test (console) -------------------------------
    con = os.path.join(adir, "console.log")
    lines = parse_console.load(con) if os.path.exists(con) else []

    class A:
        pass
    a = A()
    a.image, a.write_bytes, a.queuelen, a.seg, a.snd_buf, a.wnd = meta.get("image"), wb, q, seg, sndbuf, wnd
    bp = parse_console.check_banner(lines, a)
    g.check("boot_banner_matches_cell", not bp, "; ".join(bp))
    sp, _ = parse_console.check_selftest(lines, a)
    g.check("diag_selftest_pass_and_host_reverified", not sp, "; ".join(sp[:5]))

    # ---- instr_dump (formal gates) ---------------------------------------
    d = jload(os.path.join(adir, "instr_dump.json"))
    d2 = jload(os.path.join(adir, "instr_dump_after.json"))
    g.check("instr_dump_present", d is not None, "instr_dump.json missing/malformed")
    if d:
        g.check("run_id_match_instr_dump", d.get("run_id") == rid, d.get("run_id"))
        sc = d.get("sample_count", 0)
        g.check("instr_sample_count_nonzero", sc > 0, sc)
        g.check("bounds_snd_queuelen_max_le_limit", d.get("snd_queuelen_max", 0) <= q,
                "%s > %s" % (d.get("snd_queuelen_max"), q))
        if d.get("snd_wnd_max", 0) > 0:
            g.check("bounds_inflight_le_snd_wnd", d.get("inflight_max", 0) <= d.get("snd_wnd_max", 0),
                    "%s > %s" % (d.get("inflight_max"), d.get("snd_wnd_max")))
        g.check("stale_count_zero", d.get("stale_count", 1) == 0, d.get("stale_count"))
        s = d.get("sampler", {})
        tps = s.get("tick_per_second", 100)
        ival = max(1, s.get("interval_ms", 0) * tps // 1000)
        g.check("sampling_interval_is_protocol", s.get("interval_ms") == 20 and s.get("tier") == 2,
                "interval_ms=%s tier=%s" % (s.get("interval_ms"), s.get("tier")))
        span = d.get("sample_span_ticks", 0)
        exp = span // ival + 1
        diff = abs(exp - sc)
        g.check("timing_drift_le_0.5pct", exp > 0 and diff / float(exp) <= GATE_DRIFT_FRAC,
                "sample_count=%s expected=%s" % (sc, exp))
        g.check("gap_max_le_2x_interval", d.get("gap_max_ticks", 0) <= GATE_GAP_FACTOR * ival,
                "gap_max_ticks=%s" % d.get("gap_max_ticks"))
        span_s = span / float(tps)
        res["guest_span_s"] = span_s
        g.check("N19_guest_span_ge_59s", span_s >= MIN_SPAN_S, "span=%.2f s" % span_s)
        msum = d.get("mech_app_limited", 0) + d.get("mech_unsent_pending", 0) + d.get("mech_ack_pending", 0)
        g.check("formal_mech_sum_eq_sample_count", msum == sc, "%s != %s" % (msum, sc))
        g.check("instr_cfg_matches_cell", d.get("cfg", {}).get("TCP_SND_QUEUELEN") == q and
                d.get("cfg", {}).get("MEMP_NUM_TCP_SEG") == seg and d.get("cfg", {}).get("TCP_SND_BUF") == sndbuf
                and d.get("app_write_bytes") == wb, json.dumps(d.get("cfg")))
        g.check("detach_stops_sampler", d2 is not None and d2.get("sample_count") == sc,
                "after=%s before=%s" % (d2.get("sample_count") if d2 else None, sc))

    # ---- trace + discard window (formal helper, unmodified) --------------
    tr = os.path.join(adir, "instr.trace")
    win = None
    if d and os.path.exists(tr):
        p = subprocess.run([sys.executable, os.path.join(FORMAL, "compute_discard_windowed_mechfrac.py"),
                            os.path.join(adir, "instr_dump.json"), tr,
                            "--discard", str(DISCARD_S), "--duration", str(DURATION_S)],
                           capture_output=True, text=True)
        if p.returncode == 0:
            win = json.loads(p.stdout)
        g.check("trace_windowing_ok", p.returncode == 0, p.stderr.strip()[:200])
        if win:
            g.check("trace_complete", win.get("trace_complete") is True,
                    "rows=%s sample_count=%s" % (win.get("trace_rows_read"), win.get("instr_dump_sample_count")))
            g.check("window_nonempty", win.get("windowed") is not None, "no samples in [3,60) s")
            begin = open(tr).readline()
            g.check("run_id_match_trace", ("run_id=%s " % rid) in begin, begin.strip())
    else:
        g.check("trace_present", False, "instr.trace missing")
    res["window"] = win

    # ---- diagnostics (pilot) ---------------------------------------------
    qd = jload(os.path.join(adir, "qdiag_dump.json"))
    g.check("qdiag_dump_present", qd is not None, "qdiag_dump.json missing/malformed")
    if qd and d:
        g.check("qdiag_run_id_match", qd.get("run_id") == rid, qd.get("run_id"))
        g.check("qdiag_image_match", qd.get("image") == meta.get("image") and qd.get("write_bytes") == wb
                and qd.get("tcp_snd_queuelen") == q, "%s/%s/%s" % (qd.get("image"), qd.get("write_bytes"),
                                                                    qd.get("tcp_snd_queuelen")))
        g.check("tcp_nodelay_setsockopt_ok", qd.get("nodelay_setsockopt_ret") == 0 and qd.get("nodelay_noted") == 1,
                "ret=%s noted=%s" % (qd.get("nodelay_setsockopt_ret"), qd.get("nodelay_noted")))
        g.check("tcp_nodelay_flag_on_every_sample", qd.get("s_nodelay_set") == qd.get("s_count") > 0,
                "%s of %s" % (qd.get("s_nodelay_set"), qd.get("s_count")))
        g.check("actual_write_size_is_cell", qd.get("wr_count", 0) > 0 and qd.get("wr_len_min") == wb ==
                qd.get("wr_len_max"), "count=%s min=%s max=%s" % (qd.get("wr_count"), qd.get("wr_len_min"),
                                                                  qd.get("wr_len_max")))
        g.check("qdiag_samples_eq_instr_samples", qd.get("s_count") == d.get("sample_count"),
                "%s vs %s" % (qd.get("s_count"), d.get("sample_count")))
        g.check("qdiag_ring_aligned", qd.get("s_ring_misalign") == 0, qd.get("s_ring_misalign"))
        csum = sum(qd.get(k, 0) for k in ("s_no_pending", "s_pend_bytes", "s_pend_qfull", "s_pend_qproj",
                                          "s_pend_alloc", "s_pend_unknown"))
        g.check("qdiag_classes_exhaustive", csum == qd.get("s_count"), "%s vs %s" % (csum, qd.get("s_count")))
    qtr = os.path.join(adir, "qdiag.trace")
    if os.path.exists(qtr) and os.path.exists(tr):
        it = [l.split(",") for l in open(tr) if l[:1].isdigit()]
        qt = [l.split(",") for l in open(qtr) if l[:1].isdigit()]
        same = len(it) == len(qt) and all(x[0] == y[0] and x[1] == y[1] for x, y in zip(it, qt))
        g.check("qdiag_trace_joins_instr_trace", same, "rows %d vs %d" % (len(it), len(qt)))
    else:
        g.check("qdiag_trace_present", False, "qdiag.trace missing")

    # ---- host side --------------------------------------------------------
    csv = os.path.join(adir, "host_iperf.csv")
    if os.path.exists(csv) and os.path.getsize(csv) > 0:
        conns, summ, warn = host_connections(csv)
        g.check("single_host_connection", len(conns) == 1 and len(summ) <= 1,
                "conns=%s summaries=%s" % (list(conns), list(summ)))
        g.check("no_orphan_short_rows", not warn, warn)
        dur = max([s["end"] - s["start"] for s in summ.values()] or [0])
        res["host_duration_s"] = dur
        g.check("host_duration_ge_59s", dur >= MIN_HOST_DURATION_S, "%.1f s" % dur)
        g.check("duration_reached_flag", meta.get("duration_reached") == "1", meta.get("duration_reached"))
        p = subprocess.run([sys.executable, os.path.join(FORMAL, "interval_gate.py"), "check", csv, "0",
                            "--discard", str(DISCARD_S), "--bin", str(N8_BIN), "--band", str(N8_BAND),
                            "--allow", str(N8_ALLOW)], capture_output=True, text=True)
        outp = (p.stdout + p.stderr).strip()
        verdict = outp.split()[0] if outp else ""
        reason = outp[len(verdict):].strip()
        res["n8"] = dict(verdict=verdict, reason=reason)
        if verdict == "VALID":
            pass
        elif verdict == "INVALID":
            g.check("N8_interval_gate", False, "collapse pattern (retained, anomalous): " + reason, kind="anomaly")
        elif verdict == "INSUFFICIENT" and "run median is zero" in reason:
            g.check("N8_interval_gate", False, "run median is zero (retained, anomalous)", kind="anomaly")
        else:
            g.check("N8_interval_gate", False, "%s %s" % (verdict, reason))
    else:
        g.check("host_csv_present", False, "host_iperf.csv missing or empty")

    # ---- network path -----------------------------------------------------
    pre, post = qdisc_counts(os.path.join(adir, "qdisc_pre.txt")), qdisc_counts(os.path.join(adir, "qdisc_post.txt"))
    for name in ("qdisc_pre.txt", "qdisc_post.txt"):
        pth = os.path.join(adir, name)
        txt = open(pth).read() if os.path.exists(pth) else ""
        g.check("netem_delay_%s" % name.split(".")[0], ("netem" in txt and "delay %sms" % delay in txt), txt.split("\n")[0])
    if pre and post:
        res["qdisc_delta"] = dict(bytes=post[0] - pre[0], pkt=post[1] - pre[1], dropped=post[2] - pre[2],
                                  overlimits=post[3] - pre[3])
        g.check("qdisc_no_drops", post[2] - pre[2] == 0, post[2] - pre[2])
        g.check("qdisc_no_overlimits", post[3] - pre[3] == 0, post[3] - pre[3])
    else:
        g.check("qdisc_counters_present", False, "qdisc pre/post unreadable")
    g.check("netem_post_verified", meta.get("netem_post_ok") != "0", "netem_post.log")

    pj = jload(os.path.join(adir, "parse.json")) or {}
    g.check("no_guest_error_lines", not pj.get("guest_errors"), pj.get("guest_errors"))
    g.check("sampler_armed_once", len(pj.get("sampler_armed", [])) == 1, pj.get("sampler_armed"))
    g.check("nodelay_line_ret0", len(pj.get("nodelay_lines", [])) == 1 and "ret=0 " in pj["nodelay_lines"][0],
            pj.get("nodelay_lines"))
    stderr = os.path.join(adir, "host_iperf.stderr")
    serr = open(stderr).read().strip() if os.path.exists(stderr) else ""
    g.check("host_iperf_stderr_empty", serr == "", serr[:200])

    if g.invalid:
        vc = "INVALID"
    elif g.anomalies:
        vc = "VALID_ANOMALOUS"
    else:
        vc = "VALID_NORMAL"
    res.update(validity_class=vc, invalid_reasons=g.invalid, anomalies=g.anomalies, checks=g.checks)
    return res


def selftest():
    import tempfile
    ok = True

    def chk(name, got, want):
        nonlocal ok
        good = got == want
        ok &= good
        print("%s %s got=%r want=%r" % ("OK  " if good else "FAIL", name, got, want))

    t = tempfile.mkdtemp()
    open(os.path.join(t, "meta.txt"), "w").write("run_id=x\nmeasurement_started=0\noutcome=ABORTED_PREMEASUREMENT\n")
    chk("aborted_premeasurement", gate_attempt(t)["validity_class"], "ABORTED_PREMEASUREMENT")
    open(os.path.join(t, "meta.txt"), "a").write("measurement_started=1\n")
    r = gate_attempt(t)
    chk("started_but_no_artefacts_is_invalid", r["validity_class"], "INVALID")
    chk("missing_dump_reported", any("instr_dump_present" in x for x in r["invalid_reasons"]), True)
    f = os.path.join(t, "q.txt")
    open(f, "w").write("qdisc netem 8001: root refcnt 2 limit 1000 delay 100ms\n Sent 10 bytes 2 pkt "
                       "(dropped 1, overlimits 0 requeues 0)\n")
    chk("qdisc_parse", qdisc_counts(f), (10, 2, 1, 0, 0))
    print("GATE_SELFTEST %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "selftest":
        return selftest()
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    r = gate_attempt(sys.argv[1])
    if "--write" in sys.argv:
        with open(os.path.join(sys.argv[1], "gate.json"), "w") as f:
            json.dump(r, f, indent=1)
    print("GATE %s %s" % (r["run_id"], r["validity_class"]))
    for x in r["invalid_reasons"]:
        print("  INVALID: " + x)
    for x in r["anomalies"]:
        print("  ANOMALY: " + x)
    return 0


if __name__ == "__main__":
    sys.exit(main())
