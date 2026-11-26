#!/usr/bin/env python3
"""
Parse an RT-Thread console capture (tmux pipe-pane log) from the EXPLORATORY
queue-count pilot. Never edits the console log; writes derived files next to
it only in `attempt` mode.

Modes
  bootcheck <console.log> --image ID --write-bytes W --queuelen Q --seg S
            --snd-buf B --wnd N --run-id RID
      Verify the boot banners against the intended cell, the firmware's
      qdiag_selftest result, re-verify the self-test's own QPD_DUMP output
      against the scripted expectation (host-side, independent of the C
      checks), check the post-reset dump is all zero, and check the msh
      read-backs. Exit 0 iff everything agrees.

  attempt <console.log> --run-id RID --out-dir DIR
      Extract one attempt's artefacts into DIR:
        boot_banner.txt, selftest.txt, instr_dump.json, instr_dump_after.json,
        qdiag_dump.json, instr.trace (formal instr_trace format, readable by
        experiment/scripts/compute_discard_windowed_mechfrac.py unchanged),
        qdiag.trace, guest_log.txt (iperf/instr/qpilot lines), parse.json.
      Exit 0 iff every required artefact was found and well-formed.

  selftest
      Run this parser's own regression checks on synthetic console text.
"""
import argparse
import json
import os
import re
import sys

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def clean_lines(text):
    text = ANSI.sub("", text.replace("\r", ""))
    return text.split("\n")


def load(path):
    # newline="" disables universal-newline translation: the console emits
    # "\r\r\n", which text mode would otherwise turn into two lines.
    with open(path, "r", errors="replace", newline="") as f:
        return clean_lines(f.read())


def find_json_after(lines, prefix_re, run_id, start=0):
    """Return (index, dict) of every line whose JSON object has run_id."""
    out = []
    for i in range(start, len(lines)):
        line = lines[i]
        m = prefix_re.search(line)
        if not m:
            continue
        brace = line.find("{", m.start())
        if brace < 0:
            continue
        try:
            d = json.loads(line[brace:].strip())
        except ValueError:
            continue
        if run_id is None or d.get("run_id") == run_id:
            out.append((i, d))
    return out


INSTR_JSON = re.compile(r'^\{"run_id":"')   # anchored: QPD_DUMP lines also contain {"run_id":"
QPD_JSON = re.compile(r"QPD_DUMP \{")


def kv_line(line):
    return dict(re.findall(r"(\w+)=(\S+)", line))


def first_line(lines, prefix):
    for line in lines:
        if line.startswith(prefix):
            return line
    return None


def extract_block(lines, begin_re, end_re, header):
    """Rows between BEGIN and END markers; validates header and row shape."""
    problems = []
    b = e = None
    for i, line in enumerate(lines):
        if b is None and begin_re.match(line):
            b = i
        elif b is not None and end_re.match(line):
            e = i
            break
    if b is None or e is None:
        return None, None, ["block markers not found (begin=%s end=%s)" % (b, e)]
    body = lines[b + 1:e]
    if not body or body[0] != header:
        problems.append("unexpected header %r" % (body[0] if body else None))
        return lines[b], [], problems
    ncols = len(header.split(","))
    rows = []
    for j, line in enumerate(body[1:]):
        f = line.split(",")
        if len(f) != ncols or not all(x.isdigit() for x in f):
            problems.append("malformed row %d: %r" % (j, line[:80]))
            continue
        rows.append([int(x) for x in f])
    for k in range(1, len(rows)):
        if rows[k][0] != rows[k - 1][0] + 1:
            problems.append("non-consecutive n at row %d (%d -> %d)" % (k, rows[k - 1][0], rows[k][0]))
            break
    return lines[b], rows, problems


INSTR_HDR = "n,tick,snd_buf,cwnd,snd_wnd,queuelen,unsent,inflight"
QPD_HDR = "n,tick,cls,flags,d_bytewait,d_qfull,d_qproj,d_alloc,d_commit,d_pbuf"


def expected_selftest_dump(q, w):
    return {
        "run_id": "qpd_selftest", "wr_count": 2, "wr_len_min": 32, "wr_len_max": 4096,
        "wr_bytes": 4128, "wm_attempts": 7, "wm_avail_zero": 1, "wm_avail_partial": 1,
        "wm_progress": 2, "wm_zero_len_ok": 1, "wm_errmem": 4, "wm_err_other": 0,
        "wm_finished": 1, "wm_left_pending": 6, "tw_commit": 2, "tw_commit_zero_len": 1,
        "tw_commit_bytes": 132, "tw_pbuf_added": 2, "tw_pbuf_hist": [0, 2, 0, 0, 0, 0],
        "tw_state@tcp_out.c:315": 1, "tw_bytes@tcp_out.c:324": 1,
        "tw_qfull@tcp_out.c:336": 1, "tw_qproj@tcp_out.c:625": 1,
        "tw_segfail@tcp_out.c:629": 1, "cs_memp_seg@tcp_out.c:180": 1,
        "cs_hdr@tcp_out.c:202": 0, "alloc_concat_copy@tcp_out.c:508": 0,
        "alloc_concat_rom@tcp_out.c:530": 0, "alloc_seg_copy@tcp_out.c:574": 1,
        "alloc_seg_rom@tcp_out.c:591": 0, "alloc_seg_hdr@tcp_out.c:610": 0,
        "last_qfull_queuelen": q, "last_qfull_snd_buf": 32000, "last_qfull_len": 32,
        "last_qproj_cur": q - 1, "last_qproj_proj": q + 1, "last_qproj_snd_buf": 32000,
        "last_qproj_len": 4096, "s_count": 8, "s_no_pending": 1, "s_pend_bytes": 2,
        "s_pend_qfull": 1, "s_pend_qproj": 1, "s_pend_alloc": 2, "s_pend_unknown": 1,
        "s_pendq_space": 2, "s_qfull_live_full": 1, "s_nodelay_set": 8, "s_ring_misalign": 0,
        "nodelay_setsockopt_ret": 0, "nodelay_noted": 1, "write_bytes": w, "tcp_snd_queuelen": q,
    }


CFG_KEYS = {"run_id", "qpd_version", "image", "write_bytes", "tcp_snd_queuelen",
            "memp_num_tcp_seg", "tcp_snd_buf", "ring_slots"}


def check_reset_dump(d):
    bad = []
    for k, v in d.items():
        if k in CFG_KEYS:
            continue
        if k == "nodelay_setsockopt_ret":
            if v != -999:
                bad.append("%s=%r (want -999 'never noted')" % (k, v))
        elif k.startswith("last_") or isinstance(v, int):
            if v != 0:
                bad.append("%s=%r (want 0)" % (k, v))
        elif isinstance(v, list):
            if any(v):
                bad.append("%s=%r (want all 0)" % (k, v))
    return bad


def check_banner(lines, a):
    res = []
    instr = first_line(lines, "INSTR_CFG ")
    qp = first_line(lines, "QPILOT_CFG ")
    if instr is None:
        return ["no INSTR_CFG boot banner"]
    if qp is None:
        return ["no QPILOT_CFG boot banner"]
    ik, qk = kv_line(instr), kv_line(qp)
    want_i = {"TCP_MSS": "1460", "TCP_SND_BUF": str(a.snd_buf), "TCP_SND_QUEUELEN": str(a.queuelen),
              "MEMP_NUM_TCP_SEG": str(a.seg), "TCP_WND": str(a.wnd), "LWIP_WND_SCALE": "0",
              "TCP_SNDQUEUELOWAT": str(a.queuelen // 2), "TCP_SNDLOWAT": str(a.snd_buf // 2)}
    for k, v in want_i.items():
        if ik.get(k) != v:
            res.append("INSTR_CFG %s=%s, want %s" % (k, ik.get(k), v))
    want_q = {"image": a.image, "diag": "1", "write_bytes": str(a.write_bytes),
              "instr_app_write_bytes": str(a.write_bytes), "TCP_SND_BUF": str(a.snd_buf),
              "TCP_SND_QUEUELEN": str(a.queuelen), "MEMP_NUM_TCP_SEG": str(a.seg),
              "TCP_WND": str(a.wnd), "nodelay_requested": "1"}
    for k, v in want_q.items():
        if qk.get(k) != v:
            res.append("QPILOT_CFG %s=%s, want %s" % (k, qk.get(k), v))
    return res


def check_selftest(lines, a, start=0):
    """Returns (problems, selftest_lines)."""
    probs = []
    sl = [l for l in lines[start:] if l.startswith("QPD_SELFTEST")]
    res = [l for l in sl if l.startswith("QPD_SELFTEST_RESULT")]
    if not res:
        return ["no QPD_SELFTEST_RESULT line"], sl
    r = kv_line(res[0])
    if not res[0].startswith("QPD_SELFTEST_RESULT PASS") or r.get("failed") != "0":
        probs.append("firmware self-test did not pass: %s" % res[0])
    if r.get("image") != a.image:
        probs.append("self-test image=%s, want %s" % (r.get("image"), a.image))
    nfail = sum(1 for l in sl if l.endswith(" FAIL"))
    if nfail:
        probs.append("%d self-test check lines report FAIL" % nfail)
    dumps = find_json_after(lines, QPD_JSON, "qpd_selftest", start)
    if not dumps:
        probs.append("self-test QPD_DUMP (run_id qpd_selftest) not found")
    else:
        d = dumps[0][1]
        for k, v in expected_selftest_dump(a.queuelen, a.write_bytes).items():
            if d.get(k) != v:
                probs.append("self-test dump %s=%r, host expects %r" % (k, d.get(k), v))
    rdumps = find_json_after(lines, QPD_JSON, "qpd_selftest_reset", start)
    if not rdumps:
        probs.append("post-reset QPD_DUMP (run_id qpd_selftest_reset) not found")
    else:
        probs += ["post-reset dump " + x for x in check_reset_dump(rdumps[0][1])]
    return probs, sl


def mode_bootcheck(a):
    lines = load(a.console)
    probs = check_banner(lines, a)
    p2, _ = check_selftest(lines, a)
    probs += p2
    tier = [l for l in lines if l.startswith("instr: tier=")]
    if not tier or "tier=full" not in tier[0]:
        probs.append("instr_tier read-back: %r" % (tier[0] if tier else None))
    iv = [l for l in lines if l.startswith("instr: interval=")]
    if not iv:
        probs.append("instr_interval read-back missing")
    dumps = find_json_after(lines, INSTR_JSON, a.run_id)
    if not dumps:
        probs.append("instr_dump for %s not found" % a.run_id)
    else:
        d = dumps[-1][1]
        if d.get("app_write_bytes") != a.write_bytes:
            probs.append("instr_dump app_write_bytes=%r, want %d" % (d.get("app_write_bytes"), a.write_bytes))
        if d.get("cfg", {}).get("TCP_SND_QUEUELEN") != a.queuelen:
            probs.append("instr_dump cfg.TCP_SND_QUEUELEN mismatch")
        if d.get("sample_count") != 0:
            probs.append("instr_dump sample_count=%r after reset with no connection" % d.get("sample_count"))
    q = find_json_after(lines, QPD_JSON, a.run_id)
    if not q:
        probs.append("qdiag_dump for %s not found" % a.run_id)
    else:
        probs += ["qdiag_dump after instr_reset " + x for x in check_reset_dump(q[-1][1])]
    _, rows, tp = extract_block(lines, re.compile(r"^QPD_TRACE_BEGIN run_id=%s " % re.escape(a.run_id)),
                                re.compile(r"^QPD_TRACE_END run_id=%s$" % re.escape(a.run_id)), QPD_HDR)
    if rows is None or tp:
        probs.append("qdiag_trace block problem: %s" % tp)
    elif rows:
        probs.append("qdiag_trace has %d rows with no connection" % len(rows))
    print("BOOTCHECK image=%s console=%s" % (a.image, os.path.basename(a.console)))
    print("  banner INSTR_CFG : %s" % first_line(lines, "INSTR_CFG "))
    print("  banner QPILOT_CFG: %s" % first_line(lines, "QPILOT_CFG "))
    res = [l for l in lines if l.startswith("QPD_SELFTEST_RESULT")]
    print("  firmware self-test: %s" % (res[0] if res else None))
    print("  host re-verification of self-test dumps, reset, read-backs: %s"
          % ("OK" if not probs else "PROBLEMS"))
    for p in probs:
        print("    - " + p)
    print("BOOTCHECK_RESULT %s image=%s problems=%d" % ("PASS" if not probs else "FAIL", a.image, len(probs)))
    return 0 if not probs else 1


def mode_attempt(a):
    lines = load(a.console)
    rid = a.run_id
    os.makedirs(a.out_dir, exist_ok=True)
    out = {"run_id": rid, "problems": []}
    P = out["problems"]

    banner = [l for l in lines if l.startswith(("INSTR_CFG ", "QPILOT_CFG ", "QPILOT_WARNING "))]
    with open(os.path.join(a.out_dir, "boot_banner.txt"), "w") as f:
        f.write("\n".join(banner[:3]) + "\n")
    out["banner_instr"] = first_line(lines, "INSTR_CFG ")
    out["banner_qpilot"] = first_line(lines, "QPILOT_CFG ")

    # self-test lines (everything before instr_reset <rid>)
    reset_idx = None
    for i, l in enumerate(lines):
        if l.startswith("instr: accumulators reset, run_id=%s" % rid):
            reset_idx = i
    if reset_idx is None:
        P.append("instr_reset %s confirmation not found" % rid)
        reset_idx = len(lines)
    st = [l for l in lines[:reset_idx] if l.startswith(("QPD_SELFTEST", "QPD_DUMP"))]
    with open(os.path.join(a.out_dir, "selftest.txt"), "w") as f:
        f.write("\n".join(st) + "\n")
    res = [l for l in st if l.startswith("QPD_SELFTEST_RESULT")]
    out["selftest_result"] = res[-1] if res else None

    after = lines[reset_idx:]
    armed = [l for l in after if l.startswith("instr: sampler armed")]
    out["sampler_armed"] = armed
    nd = [l for l in after if l.startswith("qpilot: setsockopt(IPPROTO_TCP,TCP_NODELAY,1)")]
    out["nodelay_lines"] = nd
    guest = [l for l in after if l.startswith(("instr:", "qpilot:")) or "[I/iperf]" in l
             or "[W/iperf]" in l or "[E/iperf]" in l or "[E/" in l]
    with open(os.path.join(a.out_dir, "guest_log.txt"), "w") as f:
        f.write("\n".join(guest) + "\n")
    out["guest_errors"] = [l for l in guest if "[E/" in l]
    out["guest_iperf_reports"] = [l for l in guest if re.search(r"iperfc\d+: [0-9.]+ Mbps", l)]

    dumps = find_json_after(lines, INSTR_JSON, rid, reset_idx)
    if not dumps:
        P.append("no instr_dump for %s" % rid)
    else:
        with open(os.path.join(a.out_dir, "instr_dump.json"), "w") as f:
            f.write(json.dumps(dumps[0][1]) + "\n")
        if len(dumps) >= 2:
            with open(os.path.join(a.out_dir, "instr_dump_after.json"), "w") as f:
                f.write(json.dumps(dumps[1][1]) + "\n")
        else:
            P.append("second instr_dump (detach check) not found")
    out["instr_dump_count"] = len(dumps)

    q = find_json_after(lines, QPD_JSON, rid, reset_idx)
    if not q:
        P.append("no qdiag_dump for %s" % rid)
    else:
        with open(os.path.join(a.out_dir, "qdiag_dump.json"), "w") as f:
            f.write(json.dumps(q[-1][1]) + "\n")

    b, rows, tp = extract_block(lines, re.compile(r"^INSTR_TRACE_BEGIN run_id=%s " % re.escape(rid)),
                                re.compile(r"^INSTR_TRACE_END run_id=%s$" % re.escape(rid)), INSTR_HDR)
    if rows is None:
        P.append("instr_trace: " + "; ".join(tp))
    else:
        P += ["instr_trace: " + x for x in tp]
        with open(os.path.join(a.out_dir, "instr.trace"), "w") as f:
            f.write(b + "\n" + INSTR_HDR + "\n")
            for r in rows:
                f.write(",".join(str(x) for x in r) + "\n")
            f.write("INSTR_TRACE_END run_id=%s\n" % rid)
        out["instr_trace_rows"] = len(rows)
        out["instr_trace_begin"] = b

    b2, rows2, tp2 = extract_block(lines, re.compile(r"^QPD_TRACE_BEGIN run_id=%s " % re.escape(rid)),
                                   re.compile(r"^QPD_TRACE_END run_id=%s$" % re.escape(rid)), QPD_HDR)
    if rows2 is None:
        P.append("qdiag_trace: " + "; ".join(tp2))
    else:
        P += ["qdiag_trace: " + x for x in tp2]
        with open(os.path.join(a.out_dir, "qdiag.trace"), "w") as f:
            f.write(b2 + "\n" + QPD_HDR + "\n")
            for r in rows2:
                f.write(",".join(str(x) for x in r) + "\n")
            f.write("QPD_TRACE_END run_id=%s\n" % rid)
        out["qdiag_trace_rows"] = len(rows2)
        out["qdiag_trace_begin"] = b2

    with open(os.path.join(a.out_dir, "parse.json"), "w") as f:
        json.dump(out, f, indent=1)
    print("PARSE run_id=%s problems=%d" % (rid, len(P)))
    for p in P:
        print("  - " + p)
    return 0 if not P else 1


def mode_selftest(_a):
    ok = True

    def chk(name, got, want):
        nonlocal ok
        good = got == want
        ok &= good
        print("%s %s got=%r want=%r" % ("OK  " if good else "FAIL", name, got, want))

    text = ("\x1b[32m[I/iperf] x\x1b[0m\r\nINSTR_TRACE_BEGIN run_id=r1 written=3 retained_from=0 stride=1\r\n"
            + INSTR_HDR + "\r\n0,10,5,6,7,8,9,1\r\n1,12,5,6,7,8,9,1\r\n2,14,5,6,7,8,9,1\r\n"
            "INSTR_TRACE_END run_id=r1\r\n")
    lines = clean_lines(text)
    chk("ansi_stripped", lines[0], "[I/iperf] x")
    _, rows, p = extract_block(lines, re.compile(r"^INSTR_TRACE_BEGIN run_id=r1 "),
                               re.compile(r"^INSTR_TRACE_END run_id=r1$"), INSTR_HDR)
    chk("trace_rows", len(rows), 3)
    chk("trace_problems", p, [])
    bad = lines[:3] + ["0,10,5,6,7,8,9,1", "garbage[W/iperf] x", "2,14,5,6,7,8,9,1"] + lines[-2:]
    _, rows, p = extract_block(bad, re.compile(r"^INSTR_TRACE_BEGIN run_id=r1 "),
                               re.compile(r"^INSTR_TRACE_END run_id=r1$"), INSTR_HDR)
    chk("interleaved_line_detected", len(p) >= 1, True)
    chk("gap_detected", any("non-consecutive" in x for x in p), True)
    d = find_json_after(['msh />instr_dump', '{"run_id":"r1","sample_count":3}', '{"run_id":"r2"}'],
                        INSTR_JSON, "r1")
    chk("json_by_run_id", [x[1]["sample_count"] for x in d], [3])
    d = find_json_after(['QPD_DUMP {"run_id":"r1","s_count":1}', '{"run_id":"r1","sample_count":4}'],
                        INSTR_JSON, "r1")
    chk("instr_json_ignores_qpd_dump", [x[1].get("sample_count") for x in d], [4])
    import tempfile
    with tempfile.NamedTemporaryFile("wb", suffix=".log", delete=False) as tf:
        tf.write(b"a\r\r\nb\r\r\n")
    chk("crcrlf_is_one_line", load(tf.name), ["a", "b", ""])
    os.unlink(tf.name)
    zero = {"run_id": "x", "image": "A3", "ring_slots": 8192, "nodelay_setsockopt_ret": -999,
            "wr_count": 0, "tw_pbuf_hist": [0, 0, 0, 0, 0, 0], "last_qfull_tick": 0}
    chk("reset_dump_clean", check_reset_dump(zero), [])
    zero2 = dict(zero, wr_count=1, tw_pbuf_hist=[0, 1, 0, 0, 0, 0])
    chk("reset_dump_dirty", len(check_reset_dump(zero2)), 2)
    print("PARSE_SELFTEST %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["bootcheck", "attempt", "selftest"])
    ap.add_argument("console", nargs="?")
    ap.add_argument("--image")
    ap.add_argument("--write-bytes", type=int)
    ap.add_argument("--queuelen", type=int)
    ap.add_argument("--seg", type=int)
    ap.add_argument("--snd-buf", type=int)
    ap.add_argument("--wnd", type=int)
    ap.add_argument("--run-id")
    ap.add_argument("--out-dir")
    a = ap.parse_args()
    if a.mode == "selftest":
        return mode_selftest(a)
    if a.mode == "bootcheck":
        return mode_bootcheck(a)
    return mode_attempt(a)


if __name__ == "__main__":
    sys.exit(main())
