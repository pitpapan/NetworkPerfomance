#!/usr/bin/env python3
"""
alpha-1 gates and coverage fields for ONE formal attempt directory
(experiment/alpha_protocol.md sections 4-6, and section 9 for alpha-1.1).
Called by collect_run_meta.sh when --protocol-version is alpha-1 or alpha-1.1;
usable alone for inspection. The attempt is judged under the protocol version
in its own meta.txt: alpha-1.1 adds one required gate, the post-transfer
guest/host connection cross-check (guest `netstat` PCB listing vs the host
capture's client port); alpha-1 attempts (the archived campaign) predate it
and get guest_host_conn_check=not_recorded_alpha-1, never a reason.

  alpha_gates.py <attempt_dir> [--images-dir DIR]
  alpha_gates.py selftest

Prints one JSON object: {"invalid_reasons": [...], "fields": {...}}.
It never reads another attempt and never writes anything. A missing artefact
is an INVALID reason, never a passing zero. The windowing reuses the audited
functions of compute_discard_windowed_mechfrac.py (same window, same rule).
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import compute_discard_windowed_mechfrac as cdw  # noqa: E402
import host_window  # noqa: E402

RAW_DEFAULT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "..", "docs", "tfg_evidence",
                                           "raw_logs", os.environ.get("FX_DATASET", "formal_alpha"), "builds"))
VERSIONS = ("alpha-1", "alpha-1.1")
GUEST_IP = "192.168.10.2"
HOST_IP = "192.168.10.1"
IPERF_PORT = "5001"
PCB_RE = re.compile(r"^#\d+ (\S+):(\d+) <==> (\S+):(\d+) snd_nxt 0x[0-9A-Fa-f]+ rcv_nxt 0x[0-9A-Fa-f]+ state: (\S+)")
SPAN_FLOOR_S = 59.0
DISCARD_S = 3
DURATION_S = 60
INTERVAL_MS = 20
INTERVAL_TICKS = 2
REQUIRED = ["meta.txt", "console.log", "boot_banner.txt", "instr_dump.json", "instr_dump_after.json",
            "instr.trace", "parse.json", "host_iperf.csv", "host_iperf.stderr", "qdisc_pre.txt",
            "qdisc_post.txt", "ping_pre.txt", "hostmon.csv"]
QDISC_RE = re.compile(r"Sent (\d+) bytes (\d+) pkt \(dropped (\d+), overlimits (\d+) requeues (\d+)\)")


def read_meta(path):
    m = {}
    if os.path.exists(path):
        for line in open(path):
            if "=" in line:
                k, v = line.rstrip("\n").split("=", 1)
                m[k] = v          # last value wins
    return m


def jload(path):
    try:
        with open(path) as f:
            t = f.read()
        mm = re.search(r"\{.*\}", t, re.S)
        return json.loads(mm.group(0)) if mm else None
    except (OSError, ValueError):
        return None


def qdisc(path):
    if not os.path.exists(path):
        return None
    t = open(path).read()
    first = next((l for l in t.split("\n") if l.startswith("qdisc ")), None)
    m = QDISC_RE.search(t)
    if first is None or m is None:
        return None
    head = " ".join(first.split()[:3])        # "qdisc <kind> <handle>:"
    return dict(first=first.strip(), head=head, nlines=sum(1 for l in t.split("\n") if l.startswith("qdisc ")),
                bytes=int(m.group(1)), pkt=int(m.group(2)), dropped=int(m.group(3)), overlimits=int(m.group(4)))


def netem_ok(q, delay, default_qdisc):
    if q is None or q["nlines"] != 1 or " root " not in q["first"] + " ":
        return False
    if str(delay) == "0":
        return "netem" not in q["first"] and q["first"].startswith("qdisc %s " % default_qdisc)
    if not q["first"].startswith("qdisc netem "):
        return False
    if not re.search(r" delay %s(\.0)?ms( |$)" % re.escape(str(delay)), q["first"]):
        return False
    return not any(b in q["first"].lower() for b in ("jitter", "loss", "rate", "duplicate", "reorder",
                                                     "corrupt", "slot"))


def ping_avg(path):
    if not os.path.exists(path):
        return None
    m = re.search(r"= [0-9.]+/([0-9.]+)/[0-9.]+/[0-9.]+ ms", open(path).read())
    return float(m.group(1)) if m else None


def netstat_pcbs(console_path):
    """PCB lines of the LAST guest `netstat` listing in the console (the one the
    runner issues after the transfer and the evidence dumps). Returns
    (pcbs, problem): pcbs = [(section, lip, lport, rip, rport, state)]."""
    sys.path.insert(0, HERE)
    import parse_formal_console as pfc
    if not os.path.exists(console_path):
        return None, "console.log missing"
    lines = pfc.clean_lines(open(console_path, errors="replace").read())
    starts = [i for i, l in enumerate(lines) if l.strip().endswith("Active PCB states:")]
    if not starts:
        return None, "no guest netstat listing in console.log"
    pcbs, sec, seen_tw = [], "active", False
    for l in lines[starts[-1] + 1:]:
        t = l.strip()
        if not t:
            continue                       # CR/CR/LF console endings leave blank lines
        if t == "Listen PCB states:":
            sec = "listen"
            continue
        if t == "TIME-WAIT PCB states:":
            sec, seen_tw = "time_wait", True
            continue
        m = PCB_RE.match(t)
        if m:
            pcbs.append((sec,) + m.groups())
            continue
        if sec == "listen" and t.startswith("#"):
            continue
        if seen_tw:
            break
    if not seen_tw:
        return None, "guest netstat listing incomplete (no TIME-WAIT section)"
    return pcbs, None


def conn_check(console_path, host_conn):
    """Exactly one guest PCB (active or TIME-WAIT) from the guest IP to the
    receiver, and its local port equals the host capture's client port."""
    pcbs, prob = netstat_pcbs(console_path)
    if prob:
        return "missing", "required output missing: %s" % prob
    to_rx = [p for p in pcbs if p[3] == HOST_IP and p[4] == IPERF_PORT]
    if len(to_rx) != 1:
        return "mismatch", "guest lists %d connection(s) to %s:%s, expected exactly 1: %r" % (
            len(to_rx), HOST_IP, IPERF_PORT, to_rx)
    _, lip, lport, _, _, state = to_rx[0]
    if host_conn is None:
        return "mismatch", "no single host connection to compare with guest port %s" % lport
    if lip != GUEST_IP or lport != str(host_conn["sport"]):
        return "mismatch", "guest connection %s:%s (%s) != host capture client %s:%s" % (
            lip, lport, state, host_conn["src"], host_conn["sport"])
    return "match:%s:%s" % (lport, state), None


def evaluate(adir, images_dir=RAW_DEFAULT, default_qdisc=None):
    R = []
    F = {}
    if default_qdisc is None:
        try:
            default_qdisc = open("/proc/sys/net/core/default_qdisc").read().strip()
        except OSError:
            default_qdisc = "fq_codel"
    meta = read_meta(os.path.join(adir, "meta.txt"))
    rid = meta.get("run_id", os.path.basename(adir.rstrip("/")))
    F["protocol_version"] = meta.get("protocol_version", "")
    F["attempt_slot"] = meta.get("slot_id", "")
    F["attempt_number"] = meta.get("attempt_number", "")

    missing = [f for f in REQUIRED if not os.path.exists(os.path.join(adir, f))]
    if missing:
        R.append("required artefact missing: %s" % ", ".join(missing))
    if meta.get("protocol_version") not in VERSIONS:
        R.append("meta protocol_version=%r, expected one of %s" % (meta.get("protocol_version"), VERSIONS))
    if meta.get("outcome") != "COMPLETED":
        R.append("harness did not complete (outcome=%s exit=%s)" % (meta.get("outcome"), meta.get("harness_exit_code")))

    # ---- firmware identity --------------------------------------------------
    img = meta.get("image", "")
    want = None
    rec = os.path.join(images_dir, img, "sha256.txt")
    if img and os.path.exists(rec):
        mm = re.search(r"^archived_elf_sha256=(\S+)", open(rec).read(), re.M)
        want = mm.group(1) if mm else None
    F["image_sha256"] = meta.get("image_sha256", "")
    if want is None or meta.get("image_sha256") != want:
        R.append("booted image sha256 %s != registered %s for image %s" % (meta.get("image_sha256"), want, img))

    # ---- sampler configuration read-backs -----------------------------------
    pj = jload(os.path.join(adir, "parse.json")) or {}
    iv = pj.get("interval_readback") or []
    if not any(l.startswith("instr: interval=%dms (%d ticks)" % (INTERVAL_MS, INTERVAL_TICKS)) for l in iv):
        R.append("instr_interval read-back is not %d ms (%d ticks): %r" % (INTERVAL_MS, INTERVAL_TICKS, iv))
    tr = pj.get("tier_readback") or []
    if not any(l.startswith("instr: tier=full") for l in tr):
        R.append("instr_tier read-back is not full: %r" % tr)
    armed = pj.get("sampler_armed") or []
    if len(armed) != 1 or "interval=%dms (%d ticks) tier=2" % (INTERVAL_MS, INTERVAL_TICKS) not in armed[0]:
        R.append("sampler not armed exactly once at %d ms/tier 2: %r" % (INTERVAL_MS, armed))
    if pj.get("boot_banner_count") != 1:
        R.append("boot banner count %r != 1" % pj.get("boot_banner_count"))
    if pj.get("guest_errors"):
        R.append("guest error line(s): %r" % pj.get("guest_errors")[:3])
    if pj.get("problems"):
        R.append("console parse problems: %r" % pj.get("problems")[:3])

    # ---- N19 coverage floor and window coverage -----------------------------
    d = jload(os.path.join(adir, "instr_dump.json"))
    d2 = jload(os.path.join(adir, "instr_dump_after.json"))
    F["guest_span_s"] = ""
    if d and d.get("sample_count", 0) > 0:
        tps = d["sampler"]["tick_per_second"]
        span_s = d["sample_span_ticks"] / float(tps)
        F["guest_span_s"] = "%.2f" % span_s
        if span_s < SPAN_FLOOR_S:
            R.append("N19 coverage: guest span %.2f s < %.1f s" % (span_s, SPAN_FLOOR_S))
        if d2 is None or d2.get("sample_count") != d.get("sample_count"):
            R.append("detach did not stop the sampler: dump sample_count %s, later dump %s"
                     % (d.get("sample_count"), d2.get("sample_count") if d2 else None))
        trp = os.path.join(adir, "instr.trace")
        if os.path.exists(trp):
            rows = cdw.load_trace_rows(trp)
            lo = d["first_sample_tick"] + DISCARD_S * tps
            hi = d["first_sample_tick"] + DURATION_S * tps
            win = [r for r in rows if lo <= r[1] < hi]
            F["window_lo_tick"] = lo
            F["window_hi_tick"] = hi
            F["window_first_retained_tick"] = win[0][1] if win else ""
            F["window_last_retained_tick"] = win[-1][1] if win else ""
            ival = max(1, d["sampler"]["interval_ms"] * tps // 1000)
            F["window_end_observed"] = "yes" if (win and win[-1][1] >= hi - ival) else "no"
            wr = cdw.fractions(rows)
            same = (wr is not None and len(rows) == d.get("sample_count") and
                    wr["counts"]["app_limited"] == d.get("mech_app_limited") and
                    wr["counts"]["unsent_pending"] == d.get("mech_unsent_pending") and
                    wr["counts"]["ack_pending"] == d.get("mech_ack_pending"))
            F["trace_vs_dump_mech_match"] = "yes" if same else "no"
    else:
        R.append("instr_dump missing or sample_count == 0 (no N19 span)")

    # ---- host side: primary goodput window and connection identity ----------
    csvp = os.path.join(adir, "host_iperf.csv")
    F["goodput_window_mbps"] = ""
    if os.path.exists(csvp) and os.path.getsize(csvp) > 0:
        hw = host_window.compute(csvp)
        w = hw["window"]
        F["goodput_window_rows"] = w["rows"]
        F["goodput_window_zero_rows"] = w["zero_rows"]
        if w["complete"]:
            F["goodput_window_bytes"] = w["bytes"]
            F["goodput_window_mbps"] = "%.6f" % w["goodput_mbps"]
        else:
            R.append("required output missing: host [3,60) coverage: %s" % "; ".join(w["problems"][:4]))
        if hw["problems"]:
            R.append("host connection identity: %s" % "; ".join(hw["problems"]))
        host_conn = hw["conn"]
    else:
        host_conn = None
    # ---- alpha-1.1: guest/host connection cross-check (section 9) ---------
    if meta.get("protocol_version") == "alpha-1.1":
        F["guest_host_conn_check"], why = conn_check(os.path.join(adir, "console.log"), host_conn)
        if why:
            R.append("connection identity (guest/host cross-check): %s" % why)
    else:
        F["guest_host_conn_check"] = "not_recorded_%s" % meta.get("protocol_version", "")
    if os.path.exists(csvp) and os.path.getsize(csvp) > 0:
        if hw["summary"]:
            dur = hw["summary"]["end"] - hw["summary"]["start"]
            F["host_conn_duration_s"] = "%.1f" % dur
            if F.get("guest_span_s"):
                F["guest_host_span_ratio"] = "%.4f" % (float(F["guest_span_s"]) / dur)
    else:
        R.append("required output missing: host CSV empty")
    serr = os.path.join(adir, "host_iperf.stderr")
    if os.path.exists(serr) and open(serr).read().strip():
        R.append("host iperf stderr not empty: %r" % open(serr).read().strip()[:120])

    # ---- stop rule -------------------------------------------------------------
    F["duration_reached"] = meta.get("duration_reached", "")
    F["stop_met_last"] = meta.get("stop_met_last", "")
    if meta.get("duration_reached") != "1":
        R.append("dual-clock stop condition not met before the %ss watchdog (duration_reached=%s)"
                 % (meta.get("watchdog_s", "180"), meta.get("duration_reached")))

    # ---- netem and qdisc deltas ------------------------------------------------
    delay = meta.get("delay_ms", "")
    pre, post = qdisc(os.path.join(adir, "qdisc_pre.txt")), qdisc(os.path.join(adir, "qdisc_post.txt"))
    F["netem_pre_ok"] = "yes" if netem_ok(pre, delay, default_qdisc) else "no"
    F["netem_post_ok"] = "yes" if netem_ok(post, delay, default_qdisc) else "no"
    if F["netem_pre_ok"] != "yes" or meta.get("netem_pre_ok") != "1":
        R.append("wrong netem representation before the transfer for %s ms: %r" % (delay, pre["first"] if pre else None))
    if F["netem_post_ok"] != "yes" or meta.get("netem_post_ok") != "1":
        R.append("wrong netem representation after the transfer for %s ms: %r" % (delay, post["first"] if post else None))
    if pre and post:
        if pre["head"] != post["head"]:
            R.append("qdisc changed during the attempt (%s -> %s); deltas undefined" % (pre["head"], post["head"]))
        else:
            F["qdisc_delta_packets"] = post["pkt"] - pre["pkt"]
            F["qdisc_delta_dropped"] = post["dropped"] - pre["dropped"]
            F["qdisc_delta_overlimits"] = post["overlimits"] - pre["overlimits"]
            if F["qdisc_delta_dropped"] != 0:
                R.append("qdisc dropped delta=%d" % F["qdisc_delta_dropped"])
            if F["qdisc_delta_overlimits"] != 0:
                R.append("qdisc overlimits delta=%d" % F["qdisc_delta_overlimits"])
    else:
        R.append("qdisc pre/post snapshot unreadable")

    pa = ping_avg(os.path.join(adir, "ping_pre.txt"))
    F["measured_rtt_ms"] = "%.3f" % pa if pa is not None else ""
    return {"run_id": rid, "invalid_reasons": R, "fields": F}


def selftest():
    """Synthetic N19/qdisc/netem checks; the end-to-end fixture lives in
    tests/test_alpha.sh."""
    import shutil
    import tempfile
    ok = True

    def chk(name, got, want):
        nonlocal ok
        good = got == want
        ok &= good
        print("%s %s got=%r want=%r" % ("OK  " if good else "FAIL", name, got, want))

    t = tempfile.mkdtemp()
    p = os.path.join(t, "q.txt")
    open(p, "w").write("qdisc netem 8001: root refcnt 2 limit 1000 delay 500ms\n Sent 10 bytes 2 pkt "
                       "(dropped 1, overlimits 0 requeues 0)\n backlog 0b 0p requeues 0\n")
    q = qdisc(p)
    chk("qdisc_parse", (q["pkt"], q["dropped"], q["head"]), (2, 1, "qdisc netem 8001:"))
    chk("netem_500_ok", netem_ok(q, "500", "fq_codel"), True)
    chk("netem_50_not_500", netem_ok(q, "50", "fq_codel"), False)
    chk("netem_0_rejects_netem", netem_ok(q, "0", "fq_codel"), False)
    open(p, "w").write("qdisc fq_codel 0: root refcnt 2 limit 10240p flows 1024 quantum 1514 target 5ms "
                       "interval 100ms memory_limit 32Mb ecn drop_batch 64\n Sent 0 bytes 0 pkt (dropped 0, "
                       "overlimits 0 requeues 0)\n backlog 0b 0p requeues 0\n")
    chk("netem_0_default_qdisc_ok", netem_ok(qdisc(p), "0", "fq_codel"), True)
    chk("netem_0_wrong_default", netem_ok(qdisc(p), "0", "pfifo_fast"), False)
    open(p, "w").write("qdisc netem 8001: root refcnt 2 limit 1000 delay 50ms jitter 1ms\n Sent 0 bytes 0 pkt "
                       "(dropped 0, overlimits 0 requeues 0)\n")
    chk("netem_jitter_rejected", netem_ok(qdisc(p), "50", "fq_codel"), False)
    shutil.rmtree(t)
    print("ALPHA_GATES_SELFTEST %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "selftest":
        return selftest()
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("attempt_dir")
    ap.add_argument("--images-dir", default=RAW_DEFAULT)
    ap.add_argument("--default-qdisc", default=None)
    a = ap.parse_args()
    print(json.dumps(evaluate(a.attempt_dir, a.images_dir, a.default_qdisc), sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
