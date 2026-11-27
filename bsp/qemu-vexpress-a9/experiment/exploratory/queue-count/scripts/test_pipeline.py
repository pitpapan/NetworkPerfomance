#!/usr/bin/env python3
"""
Synthetic end-to-end test of the host-side pipeline (gate_attempt.py +
analyse.py). Builds COMPLETELY SYNTHETIC attempt directories in a temporary
directory -- never under docs/tfg_evidence/raw_logs -- for crafted
scenarios, runs the real gate and analysis code on them, and checks that
validity classes, key metrics and the pre-registered verdict come out as
designed. These fixtures are test inputs, not measurements.

Usage: test_pipeline.py      (exit 0 = all checks pass)
"""
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gate_attempt as G  # noqa: E402
import parse_console as P  # noqa: E402

CELLS = {"A1": (4096, 44), "A2": (4096, 88), "A3": (32, 44), "A4": (32, 88)}
SCHED = [("qpilot_A1_1", "A1", "1"), ("qpilot_A2_1", "A2", "1"), ("qpilot_A3_1", "A3", "1"),
         ("qpilot_A4_1", "A4", "1"), ("qpilot_A4_2", "A4", "2"), ("qpilot_A3_2", "A3", "2"),
         ("qpilot_A2_2", "A2", "2"), ("qpilot_A1_2", "A1", "2")]
N, T0, TPS = 3026, 5000, 100          # 60.5 s at 20 ms


def real_sha(img):
    t = open(os.path.join(G.RAW, "builds", img, "sha256.txt")).read()
    return re.search(r"^archived_elf_sha256=(\S+)", t, re.M).group(1)


def selftest_lines(img, w, q):
    d = P.expected_selftest_dump(q, w)
    d.update(qpd_version=1, image=img, memp_num_tcp_seg=96, tcp_snd_buf=32768, ring_slots=8192)
    z = {k: (0 if not isinstance(v, list) else [0] * 6) for k, v in d.items()}
    z.update(run_id="qpd_selftest_reset", qpd_version=1, image=img, write_bytes=w, tcp_snd_queuelen=q,
             memp_num_tcp_seg=96, tcp_snd_buf=32768, ring_slots=8192, nodelay_setsockopt_ret=-999)
    return ["QPD_DUMP " + json.dumps(d, separators=(",", ":")),
            "QPD_DUMP " + json.dumps(z, separators=(",", ":")),
            "QPD_SELFTEST_RESULT PASS checks=56 failed=0 image=%s" % img]


def make_attempt(root, rid, img, pair, prof, short_span=False, qdisc_drop=0):
    """prof: dict(cls=..., tput=Mbps, qfull_per_sample=..., snd_buf=..., queuelen=..., inflight=...)"""
    w, q = CELLS[img]
    d = os.path.join(root, "attempts", rid)
    os.makedirs(d)
    n = 1500 if short_span else N
    cls_id = {"no": 0, "bytes": 1, "qfull": 2}[prof["cls"]]
    meta = dict(run_id=rid, kind="attempt", image=img, write_bytes=w, tcp_snd_queuelen=q, memp_num_tcp_seg=96,
                tcp_snd_buf=32768, tcp_wnd=2048, netem_delay_ms=100, measurement_started=1, outcome="COMPLETED",
                image_sha256=real_sha(img), duration_reached=1, client_cmd_unix="1000000000.0")
    open(os.path.join(d, "meta.txt"), "w").write("".join("%s=%s\n" % kv for kv in meta.items()))
    banner = ("INSTR_CFG TCP_MSS=1460 TCP_SND_BUF=32768 TCP_SND_QUEUELEN=%d MEMP_NUM_TCP_SEG=96 TCP_WND=2048 "
              "TCP_OVERSIZE=1460 TCP_SNDLOWAT=16384 TCP_SNDQUEUELOWAT=%d LWIP_WND_SCALE=0" % (q, q // 2))
    qcfg = ("QPILOT_CFG image=%s diag=1 write_bytes=%d instr_app_write_bytes=%d TCP_SND_BUF=32768 "
            "TCP_SND_QUEUELEN=%d MEMP_NUM_TCP_SEG=96 TCP_MSS=1460 TCP_WND=2048 nodelay_requested=1 "
            "ring_slots=8192" % (img, w, w, q))
    con = [banner, qcfg] + selftest_lines(img, w, q) + [
        "instr: accumulators reset, run_id=%s" % rid, "instr: sampler armed on fd=4 interval=20ms (2 ticks) tier=2",
        "qpilot: setsockopt(IPPROTO_TCP,TCP_NODELAY,1) ret=0 write_bytes=%d" % w]
    open(os.path.join(d, "console.log"), "w").write("\r\r\n".join(con) + "\r\r\n")
    json.dump(dict(sampler_armed=[con[-2]], nodelay_lines=[con[-1]], guest_errors=[]),
              open(os.path.join(d, "parse.json"), "w"))
    rows_i, rows_q = [], []
    pend = 0 if cls_id == 0 else 1
    for i in range(n):
        tick = T0 + 2 * i
        c = cls_id if i % 10 else 0             # 10 % of samples: no pending write
        rows_i.append([i, tick, prof["snd_buf"], 60000, 65535, prof["queuelen"], 0, prof["inflight"]])
        dq = prof["qfull_per_sample"] if c == 2 else 0
        rows_q.append([i, tick, c, 1 | (2 if c else 0), 1 if c == 1 else 0, dq, 0, 0, 2, 2])
    with open(os.path.join(d, "instr.trace"), "w") as f:
        f.write("INSTR_TRACE_BEGIN run_id=%s written=%d retained_from=0 stride=1\n%s\n" % (rid, n, P.INSTR_HDR))
        f.writelines(",".join(map(str, r)) + "\n" for r in rows_i)
        f.write("INSTR_TRACE_END run_id=%s\n" % rid)
    with open(os.path.join(d, "qdiag.trace"), "w") as f:
        f.write("QPD_TRACE_BEGIN run_id=%s written=%d retained_from=0 stride=1\n%s\n" % (rid, n, P.QPD_HDR))
        f.writelines(",".join(map(str, r)) + "\n" for r in rows_q)
        f.write("QPD_TRACE_END run_id=%s\n" % rid)
    app = sum(1 for r in rows_i if r[2] > 0)
    dump = dict(run_id=rid, cfg=dict(TCP_MSS=1460, TCP_SND_BUF=32768, TCP_SND_QUEUELEN=q, MEMP_NUM_TCP_SEG=96,
                                     TCP_WND=2048), sampler=dict(interval_ms=20, tier=2, tick_per_second=TPS),
                sample_count=n, stale_count=0, first_sample_tick=T0, last_sample_tick=T0 + 2 * (n - 1),
                sample_span_ticks=2 * (n - 1), gap_min_ticks=2, gap_max_ticks=2, nrtx_max=0,
                nrtx_nonzero_count=0, snd_queuelen_max=prof["queuelen"], inflight_max=prof["inflight"],
                snd_wnd_max=65535, cwnd_max=60000, app_write_bytes=w, mech_app_limited=app,
                mech_unsent_pending=0, mech_ack_pending=n - app, trace_written=n)
    json.dump(dump, open(os.path.join(d, "instr_dump.json"), "w"))
    json.dump(dump, open(os.path.join(d, "instr_dump_after.json"), "w"))
    counts = [sum(1 for r in rows_q if r[2] == k) for k in range(6)]
    qd = dict(run_id=rid, image=img, write_bytes=w, tcp_snd_queuelen=q, nodelay_setsockopt_ret=0, nodelay_noted=1,
              wr_count=1000, wr_len_min=w, wr_len_max=w, s_count=n, s_nodelay_set=n, s_ring_misalign=0,
              s_no_pending=counts[0], s_pend_bytes=counts[1], s_pend_qfull=counts[2], s_pend_qproj=0,
              s_pend_alloc=0, s_pend_unknown=0)
    json.dump(qd, open(os.path.join(d, "qdiag_dump.json"), "w"))
    bps = int(prof["tput"] * 1e6)
    with open(os.path.join(d, "host_iperf.csv"), "w") as f:
        for s in range(61):
            f.write("2026112600%04d,192.168.10.2,49153,192.168.10.1,5001,1,%.1f-%.1f,%d,%d\n"
                    % (s, s, s + 1, bps // 8, bps))
        f.write("20261126000099,192.168.10.2,49153,192.168.10.1,5001,1,0.0-61.0,%d,%d\n" % (bps // 8 * 61, bps))
    open(os.path.join(d, "host_iperf.stderr"), "w").write("")
    q0 = "qdisc netem 8001: root refcnt 2 limit 1000 delay 100ms\n Sent %d bytes %d pkt (dropped %d, overlimits 0 requeues 0)\n"
    open(os.path.join(d, "qdisc_pre.txt"), "w").write(q0 % (0, 0, 0))
    open(os.path.join(d, "qdisc_post.txt"), "w").write(q0 % (100000, 2000, qdisc_drop))
    for nm, v in (("tap0_stats_pre.txt", 0), ("tap0_stats_post.txt", 1)):
        open(os.path.join(d, nm), "w").write("".join("%s=%d\n" % (k, x * v) for k, x in (
            ("rx_packets", 4000), ("rx_bytes", 4000 * 86), ("rx_dropped", 0), ("rx_errors", 0),
            ("tx_packets", 2000), ("tx_bytes", 2000 * 54), ("tx_dropped", 0), ("tx_errors", 0))))
    open(os.path.join(d, "ping_pre.txt"), "w").write("rtt min/avg/max/mdev = 100.1/100.4/100.9/0.2 ms\n")
    with open(os.path.join(d, "hostmon.csv"), "w") as f:
        f.write("ts,unix,cpu_user,cpu_nice,cpu_sys,cpu_idle,cpu_iowait,cpu_irq,cpu_softirq,cpu_steal,ctxt,"
                "procs_running,procs_blocked,load1,qemu_exec_ms,qemu_rundelay_ms,qemu_slices,iperf_exec_ms,"
                "iperf_rundelay_ms,iperf_slices\n")
        for s in range(70):
            f.write("x,%d,5,0,5,180,0,0,10,0,900,1,0,0.4,150.0,10.0,200,1.0,0.1,10\n" % (1000000000 + s))


PROFILES = {
    "A1": dict(cls="bytes", tput=2.60, qfull_per_sample=0, snd_buf=0, queuelen=24, inflight=32768),
    "A2": dict(cls="bytes", tput=2.62, qfull_per_sample=0, snd_buf=0, queuelen=24, inflight=32768),
    "A3": dict(cls="qfull", tput=0.110, qfull_per_sample=2, snd_buf=31360, queuelen=44, inflight=1408),
}


def scenario(root, a4_prof_by_pair, extra=None):
    with open(os.path.join(root, "schedule.csv"), "w") as f:
        f.write("order,run_id,cell,kind,pair\n")
        for i, (rid, c, p) in enumerate(SCHED, 1):
            f.write("%d,%s,%s,attempt,%s\n" % (i, rid, c, p))
    for rid, c, p in SCHED:
        prof = a4_prof_by_pair[p] if c == "A4" else PROFILES[c]
        kw = (extra or {}).get(rid, {})
        make_attempt(root, rid, c, p, prof, **kw)


def run_analyse(root):
    out = os.path.join(root, "out")
    p = subprocess.run([sys.executable, os.path.join(HERE, "analyse.py"), "--raw", root, "--out", out,
                        "--schedule", os.path.join(root, "schedule.csv")], capture_output=True, text=True)
    if p.returncode != 0:
        print(p.stdout, p.stderr)
    summ = json.load(open(os.path.join(out, "processed", "summary.json")))
    res = list(csv.DictReader(open(os.path.join(out, "results.csv"))))
    return summ, res, p.stdout


def main():
    ok = True

    def chk(name, got, want):
        nonlocal ok
        good = got == want
        ok &= good
        print("%s %s got=%r want=%r" % ("OK  " if good else "FAIL", name, got, want))

    a4_bound = dict(cls="qfull", tput=0.220, qfull_per_sample=4, snd_buf=30000, queuelen=88, inflight=2816)
    a4_same = dict(cls="qfull", tput=0.165, qfull_per_sample=2, snd_buf=30000, queuelen=88, inflight=2816)
    a4_relieved = dict(cls="qfull", tput=0.165, qfull_per_sample=1, snd_buf=30000, queuelen=88, inflight=2816)
    a4_noeffect = dict(cls="qfull", tput=0.112, qfull_per_sample=2, snd_buf=30000, queuelen=88, inflight=1408)
    G2KEY = "G2_A4_goodput_ratio_ge_threshold_both_pairs"

    # 1. AMENDMENT 01 REGRESSION (higher refusals): A4 still queue-bound at 88, 2x goodput in both
    #    pairs but MORE windowed refusals than A3; every other GO condition holds -> GO. Under v1
    #    this case was INCONCLUSIVE only because refusals did not fall; that must not recur.
    t = tempfile.mkdtemp(prefix="qp_test_")
    scenario(t, {"1": a4_bound, "2": a4_bound})
    s, res, out = run_analyse(t)
    ev = s["evaluation"]
    chk("bound.protocol_version", s["protocol_version"], "v1+A01+A02")
    chk("bound.all_valid", sorted(set(r["validity_class"] for r in res)), ["VALID_NORMAL"])
    chk("bound.G1", ev["criteria"]["G1_A3_queue_limited_with_byte_space"]["ok"], True)
    chk("bound.G2", ev["criteria"][G2KEY]["ok"], True)
    chk("bound.G3", ev["criteria"]["G3_4096B_control_no_queue_effect"]["ok"], True)
    chk("bound.G4", ev["criteria"]["G4_no_measured_competing_cause"]["ok"], True)
    chk("bound.no_stop", [k for k, v in ev["stop"].items() if v["met"]], [])
    chk("bound.refusals_higher_descriptive",
        [d["descriptive"]["refusals_A4"] > d["descriptive"]["refusals_A3"] for d in ev["criteria"][G2KEY]["detail"]],
        [True, True])
    chk("bound.A4_fewer_refusals_descriptive",
        [d["descriptive"]["A4_fewer_refusals"] for d in ev["criteria"][G2KEY]["detail"]], [False, False])
    chk("bound.A4_still_queue_limited_reported",
        [x["still_queue_limited"] for x in ev["a4_queue_limit_descriptive"]], [True, True])
    chk("bound.verdict", ev["verdict"], "GO")
    a3 = [r for r in res if r["run_id"] == "qpilot_A3_1"][0]
    chk("bound.A3_frac_queue_pending", round(float(a3["frac_queue_pending"]), 2), 0.9)
    chk("bound.A3_space_frac", float(a3["queue_pending_space_frac"]), 1.0)
    chk("bound.A3_pbuf_per_commit", float(a3["win_pbuf_per_commit"]), 1.0)
    chk("bound.A3_tput", float(a3["tput_window_mbps"]), 0.11)
    chk("bound.A3_bytes_per_entry", float(a3["queued_bytes_per_queue_entry_median"]), 32.0)
    chk("bound.raw_paths_recorded", a3["raw_dir"].endswith("attempts/qpilot_A3_1"), True)
    shutil.rmtree(t)

    # 1b. AMENDMENT 01 REGRESSION (unchanged refusals): A4 1.5x goodput, SAME windowed refusal
    #     count as A3, every other GO condition holds -> GO, not INCONCLUSIVE.
    t = tempfile.mkdtemp(prefix="qp_test_")
    scenario(t, {"1": a4_same, "2": a4_same})
    s, res, out = run_analyse(t)
    ev = s["evaluation"]
    chk("same.refusals_equal_descriptive",
        [d["descriptive"]["refusals_A4"] == d["descriptive"]["refusals_A3"] for d in ev["criteria"][G2KEY]["detail"]],
        [True, True])
    chk("same.G2", ev["criteria"][G2KEY]["ok"], True)
    chk("same.verdict", ev["verdict"], "GO")
    shutil.rmtree(t)

    # 7. INCONCLUSIVE is still reachable for a reason unrelated to refusals: the 4096-B control
    #    fails (A2 30 % faster than A1), no STOP condition, everything else as in case 1.
    t = tempfile.mkdtemp(prefix="qp_test_")
    SAVED_A2 = dict(PROFILES["A2"])
    PROFILES["A2"] = dict(PROFILES["A2"], tput=2.60 * 1.30)
    scenario(t, {"1": a4_bound, "2": a4_bound})
    s, res, out = run_analyse(t)
    ev = s["evaluation"]
    chk("control_fails.G3", ev["criteria"]["G3_4096B_control_no_queue_effect"]["ok"], False)
    chk("control_fails.no_stop", [k for k, v in ev["stop"].items() if v["met"]], [])
    chk("control_fails.verdict", ev["verdict"], "INCONCLUSIVE")
    PROFILES["A2"] = SAVED_A2
    shutil.rmtree(t)

    # 2. relieved: faster AND fewer refusals -> GO
    t = tempfile.mkdtemp(prefix="qp_test_")
    scenario(t, {"1": a4_relieved, "2": a4_relieved})
    s, res, out = run_analyse(t)
    chk("relieved.verdict", s["evaluation"]["verdict"], "GO")
    shutil.rmtree(t)

    # 3. no effect in pair 2 -> STOP (S2)
    t = tempfile.mkdtemp(prefix="qp_test_")
    scenario(t, {"1": a4_relieved, "2": a4_noeffect})
    s, res, out = run_analyse(t)
    chk("noeffect.S2", s["evaluation"]["stop"]["S2_no_repeatable_q_effect"]["met"], True)
    chk("noeffect.verdict", s["evaluation"]["verdict"], "STOP")
    shutil.rmtree(t)

    # 4. invalid attempts: short guest span (N19) and a qdisc drop -> INVALID; missing pairs -> INCONCLUSIVE
    t = tempfile.mkdtemp(prefix="qp_test_")
    scenario(t, {"1": a4_relieved, "2": a4_relieved},
             extra={"qpilot_A3_2": dict(short_span=True), "qpilot_A4_1": dict(qdisc_drop=3)})
    s, res, out = run_analyse(t)
    r = {x["run_id"]: x for x in res}
    chk("invalid.N19_span", r["qpilot_A3_2"]["validity_class"], "INVALID")
    chk("invalid.N19_reason", "N19_guest_span_ge_59s" in r["qpilot_A3_2"]["invalid_reasons"], True)
    chk("invalid.qdisc_drop", "qdisc_no_drops" in r["qpilot_A4_1"]["invalid_reasons"], True)
    chk("invalid.rows_kept", len(res), 8)
    chk("invalid.verdict", s["evaluation"]["verdict"], "INCONCLUSIVE")
    shutil.rmtree(t)

    # 5. count limit never active in A3 -> STOP (S1)
    t = tempfile.mkdtemp(prefix="qp_test_")
    PROFILES_SAVED = dict(PROFILES["A3"])
    PROFILES["A3"] = dict(cls="no", tput=0.5, qfull_per_sample=0, snd_buf=31000, queuelen=10, inflight=500)
    scenario(t, {"1": a4_relieved, "2": a4_relieved})
    s, res, out = run_analyse(t)
    chk("inactive.S1", s["evaluation"]["stop"]["S1_count_limit_not_active"]["met"], True)
    chk("inactive.verdict", s["evaluation"]["verdict"], "STOP")
    PROFILES["A3"] = PROFILES_SAVED
    shutil.rmtree(t)

    # 6. no attempt run at all -> NOT_EVALUATED, every scheduled row kept as NOT_RUN
    t = tempfile.mkdtemp(prefix="qp_test_")
    with open(os.path.join(t, "schedule.csv"), "w") as f:
        f.write("order,run_id,cell,kind,pair\n1,qpilot_A1_1,A1,attempt,1\n")
    os.makedirs(os.path.join(t, "attempts"))
    s, res, out = run_analyse(t)
    chk("none.verdict", s["evaluation"]["verdict"], "NOT_EVALUATED")
    chk("none.row_kept", [r["status"] for r in res], ["NOT_RUN"])
    shutil.rmtree(t)

    print("PIPELINE_TEST %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
