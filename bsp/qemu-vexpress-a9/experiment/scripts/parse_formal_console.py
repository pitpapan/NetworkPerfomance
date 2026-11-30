#!/usr/bin/env python3
"""
Extract one alpha-1 formal attempt's guest-side artefacts from its RT-Thread
console capture (tmux pipe-pane log). Never edits the console log.

  parse_formal_console.py attempt <console.log> --run-id RID --out-dir DIR
      writes DIR/boot_banner.txt, instr_dump.json, instr_dump_after.json,
      instr.trace (instr_trace format, readable by
      compute_discard_windowed_mechfrac.py), guest_log.txt, parse.json.
      Exit 0 iff every required artefact was found and well-formed.
  parse_formal_console.py selftest

Adapted from the audited exploratory parser (queue-count study,
2733eeb:.../queue-count/scripts/parse_console.py): CR/CR/LF handling, ANSI
stripping, JSON located by run_id with an anchored prefix, trace block
validation (header, row shape, consecutive n). The qdiag/self-test parts of
that parser belong to the exploratory firmware and are not used here.
"""
import argparse
import json
import os
import re
import sys

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
INSTR_JSON = re.compile(r'^\{"run_id":"')
INSTR_HDR = "n,tick,snd_buf,cwnd,snd_wnd,queuelen,unsent,inflight"


def clean_lines(text):
    return ANSI.sub("", text.replace("\r", "")).split("\n")


def load(path):
    # newline="" keeps "\r\r\n" from becoming two lines
    with open(path, "r", errors="replace", newline="") as f:
        return clean_lines(f.read())


def find_json(lines, run_id, start=0):
    out = []
    for i in range(start, len(lines)):
        line = lines[i]
        if not INSTR_JSON.search(line):
            continue
        try:
            d = json.loads(line.strip())
        except ValueError:
            continue
        if d.get("run_id") == run_id:
            out.append((i, d))
    return out


def extract_block(lines, begin_re, end_re, header):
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
        return lines[b], [], ["unexpected header %r" % (body[0] if body else None)]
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


def mode_attempt(a):
    lines = load(a.console)
    rid = a.run_id
    os.makedirs(a.out_dir, exist_ok=True)
    out = {"run_id": rid, "problems": []}
    P = out["problems"]

    banner = [l for l in lines if l.startswith("INSTR_CFG ")]
    with open(os.path.join(a.out_dir, "boot_banner.txt"), "w") as f:
        f.write("\n".join(banner) + ("\n" if banner else ""))
    out["boot_banner_count"] = len(banner)
    if len(banner) != 1:
        P.append("expected exactly 1 INSTR_CFG boot banner, found %d" % len(banner))

    reset_idx = None
    for i, l in enumerate(lines):
        if l.startswith("instr: accumulators reset, run_id=%s" % rid):
            reset_idx = i
    if reset_idx is None:
        P.append("instr_reset %s confirmation not found" % rid)
        reset_idx = len(lines)
    before = lines[:reset_idx]
    out["interval_readback"] = [l for l in before if l.startswith("instr: interval=")]
    out["tier_readback"] = [l for l in before if l.startswith("instr: tier=")]

    after = lines[reset_idx:]
    out["sampler_armed"] = [l for l in after if l.startswith("instr: sampler armed")]
    guest = [l for l in after if l.startswith("instr:") or "[I/iperf]" in l or "[W/iperf]" in l
             or "[E/" in l or "[W/" in l]
    with open(os.path.join(a.out_dir, "guest_log.txt"), "w") as f:
        f.write("\n".join(guest) + "\n")
    out["guest_errors"] = [l for l in guest if "[E/" in l]
    out["guest_iperf_reports"] = [l for l in guest if re.search(r"iperfc\d+: [0-9.]+ Mbps!", l)]
    out["disconnect_lines"] = [l for l in guest if "Disconnected, iperf server shut down!" in l]

    dumps = find_json(lines, rid, reset_idx)
    out["instr_dump_count"] = len(dumps)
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
    d = find_json(['msh />instr_dump', '{"run_id":"r1","sample_count":3}', '{"run_id":"r2"}'], "r1")
    chk("json_by_run_id", [x[1]["sample_count"] for x in d], [3])
    import tempfile
    with tempfile.NamedTemporaryFile("wb", suffix=".log", delete=False) as tf:
        tf.write(b"a\r\r\nb\r\r\n")
    chk("crcrlf_is_one_line", load(tf.name), ["a", "b", ""])
    os.unlink(tf.name)
    print("PARSE_SELFTEST %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["attempt", "selftest"])
    ap.add_argument("console", nargs="?")
    ap.add_argument("--run-id")
    ap.add_argument("--out-dir")
    a = ap.parse_args()
    if a.mode == "selftest":
        return mode_selftest(a)
    return mode_attempt(a)


if __name__ == "__main__":
    sys.exit(main())
