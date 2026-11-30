#!/usr/bin/env python3
"""
alpha-1 primary goodput: receiver bytes in host-relative [3,60) s of ONE
attempt's single connection, from its own iperf2 `-y C -i 1` capture.

  host_window.py <host_iperf.csv> [--lo 3] [--hi 60] [--guest-ip 192.168.10.2] [--port 5001]
  host_window.py selftest

Prints one JSON object. Row rules (experiment/alpha_protocol.md section 5):
  - a 9-field row is "ts,src_ip,src_port,dst_ip,dst_port,id,a-b,bytes,bps";
    a zero-byte second is a 6-field short row "ts,,id,a-b,0,0" (counted as 0
    bytes, attributed through its transfer id, never dropped);
  - rows longer than 1.6 s are whole-connection summaries (diagnostic only);
  - the window must be covered by exactly the per-second rows with start
    lo, lo+1, ..., hi-1 and end = start + 1 (+-0.05 s): no duplicate, missing
    or misaligned row, and no other row may start inside the window;
  - otherwise `window.complete` is false, `goodput_mbps` is null and the
    reason is in `problems`. There is no fallback to the summary row.
Connection identity: exactly one transfer id with 9-field rows, from the
guest IP to the receiver port; every short row's id must be that id.
Exit 0 always when the file could be read (the caller gates on the JSON);
1 if it could not be read.
"""
import json
import sys

TOL = 0.05


def parse(path):
    normal, short, bad = [], [], 0
    with open(path) as f:
        for line in f:
            s = line.strip()
            if not s:
                continue
            p = s.split(",")
            try:
                if len(p) >= 9:
                    a, b = [float(x) for x in p[6].split("-")]
                    normal.append(dict(id=p[5], src=p[1], sport=p[2], dst=p[3], dport=p[4],
                                       a=a, b=b, bytes=int(p[7]), bps=int(p[8])))
                elif len(p) == 6:
                    a, b = [float(x) for x in p[3].split("-")]
                    short.append(dict(id=p[2], a=a, b=b, bytes=int(p[4]), bps=int(p[5])))
                else:
                    bad += 1
            except ValueError:
                bad += 1
    return normal, short, bad


def compute(path, lo=3, hi=60, guest_ip="192.168.10.2", port="5001"):
    normal, short, bad = parse(path)
    problems = []
    if bad:
        problems.append("%d unrecognised row(s)" % bad)
    ids = []
    for r in normal:
        if r["id"] not in ids:
            ids.append(r["id"])
    out = {"conn_count": len(ids), "conn": None, "summary": None, "problems": problems}
    if len(ids) != 1:
        problems.append("expected exactly one connection, found %d (ids %s)" % (len(ids), ids))
    else:
        r0 = [r for r in normal if r["id"] == ids[0]][0]
        out["conn"] = dict(id=ids[0], src=r0["src"], sport=r0["sport"], dst=r0["dst"], dport=r0["dport"])
        if r0["src"] != guest_ip or r0["dport"] != str(port):
            problems.append("connection %s:%s -> port %s is not from %s to port %s"
                            % (r0["src"], r0["sport"], r0["dport"], guest_ip, port))
    orphan = sorted(set(r["id"] for r in short) - set(ids))
    if orphan:
        problems.append("short (zero) rows with unattributable transfer id(s) %s" % orphan)

    # Only the identified connection's rows enter the window; with no single
    # identified connection the window cannot be established.
    keep = ids[0] if len(ids) == 1 else None
    rows = [dict(r, zero=False) for r in normal if r["id"] == keep] + \
           [dict(r, zero=True) for r in short if r["id"] == keep]
    summaries = [r for r in rows if r["b"] - r["a"] > 1.6]
    intervals = [r for r in rows if r["b"] - r["a"] <= 1.6]
    if len(summaries) == 1:
        s = summaries[0]
        out["summary"] = dict(start=s["a"], end=s["b"], bytes=s["bytes"], bps=s["bps"])
    elif len(summaries) > 1:
        problems.append("%d summary rows" % len(summaries))

    inwin = [r for r in intervals if lo - TOL <= r["a"] < hi - TOL]
    wp = []
    by_start = {}
    for r in inwin:
        k = int(round(r["a"]))
        if abs(r["a"] - k) > TOL or abs((r["b"] - r["a"]) - 1.0) > TOL:
            wp.append("misaligned or partial row %.2f-%.2f inside the window" % (r["a"], r["b"]))
            continue
        by_start.setdefault(k, []).append(r)
    for k in range(lo, hi):
        n = len(by_start.get(k, []))
        if n == 0:
            wp.append("missing row %d-%d" % (k, k + 1))
        elif n > 1:
            wp.append("duplicate row %d-%d (x%d)" % (k, k + 1, n))
    complete = not wp
    nrows = sum(len(v) for v in by_start.values())
    wbytes = sum(r["bytes"] for v in by_start.values() for r in v)
    zero = sum(1 for v in by_start.values() for r in v if r["bytes"] == 0)
    win = dict(lo_s=lo, hi_s=hi, rows=nrows, required_rows=hi - lo, zero_rows=zero,
               complete=complete, bytes=wbytes if complete else None,
               goodput_mbps=(wbytes * 8.0 / (hi - lo) / 1e6) if complete else None,
               problems=wp)
    out["window"] = win
    ends = [r["b"] for r in intervals]
    out["last_interval_end_s"] = max(ends) if ends else None
    return out


def selftest():
    import os
    import tempfile
    ok = True

    def chk(name, got, want):
        nonlocal ok
        good = got == want
        ok &= good
        print("%s %s got=%r want=%r" % ("OK  " if good else "FAIL", name, got, want))

    def csv(rows):
        f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False)
        f.write("\n".join(rows) + "\n")
        f.close()
        return f.name

    def full(n_end=61, zero_at=(), extra=()):
        rows = []
        for k in range(0, n_end):
            if k in zero_at:
                rows.append("19700101000000,,3,%d.0-%d.0,0,0" % (k, k + 1))
            else:
                rows.append("20261130120000,192.168.10.2,49153,192.168.10.1,5001,3,%d.0-%d.0,65536,524288" % (k, k + 1))
        rows.append("20261130120100,192.168.10.2,49153,192.168.10.1,5001,3,%d.0-%d.4,30000,600000" % (n_end, n_end))
        rows += list(extra)
        rows.append("20261130120100,192.168.10.2,49153,192.168.10.1,5001,3,0.0-%d.4,9999999,1" % n_end)
        return rows

    p = csv(full(zero_at=(10, 11)))
    r = compute(p)
    chk("complete_with_zero_rows", r["window"]["complete"], True)
    chk("zero_rows_counted", r["window"]["zero_rows"], 2)
    chk("bytes_direct_arithmetic", r["window"]["bytes"], 65536 * 55)
    chk("goodput_direct_arithmetic", round(r["window"]["goodput_mbps"], 9), round(65536 * 55 * 8 / 57 / 1e6, 9))
    chk("single_conn", (r["conn_count"], r["problems"]), (1, []))
    chk("summary_is_diagnostic_only", r["summary"]["bytes"], 9999999)
    os.unlink(p)

    rows = full()
    rows = [x for x in rows if ",30.0-31.0," not in x]
    p = csv(rows)
    r = compute(p)
    chk("missing_row_incomplete", (r["window"]["complete"], r["window"]["goodput_mbps"]), (False, None))
    chk("missing_row_named", any("missing row 30-31" in x for x in r["window"]["problems"]), True)
    os.unlink(p)

    # host stopped early: last row 59.0-59.6 (misleading partial last row)
    rows = [x for x in full(n_end=59)][:-2]
    rows.append("20261130120100,192.168.10.2,49153,192.168.10.1,5001,3,59.0-59.6,30000,400000")
    rows.append("20261130120100,192.168.10.2,49153,192.168.10.1,5001,3,0.0-59.6,9999999,1")
    p = csv(rows)
    r = compute(p)
    chk("partial_last_row_incomplete", r["window"]["complete"], False)
    os.unlink(p)

    p = csv(full(extra=["20261130120000,192.168.10.2,49155,192.168.10.1,5001,4,0.0-1.0,1000,8000"]))
    r = compute(p)
    chk("second_connection_flagged", r["conn_count"], 2)
    os.unlink(p)

    p = csv(full(extra=["19700101000000,,9,20.0-21.0,0,0"]))
    r = compute(p)
    chk("orphan_short_row_flagged", any("unattributable" in x for x in r["problems"]), True)
    chk("orphan_does_not_duplicate_window", r["window"]["complete"], True)
    os.unlink(p)
    print("HOST_WINDOW_SELFTEST %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "selftest":
        return selftest()
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--lo", type=int, default=3)
    ap.add_argument("--hi", type=int, default=60)
    ap.add_argument("--guest-ip", default="192.168.10.2")
    ap.add_argument("--port", default="5001")
    a = ap.parse_args()
    try:
        r = compute(a.csv, a.lo, a.hi, a.guest_ip, a.port)
    except OSError as e:
        print("FATAL: %s" % e, file=sys.stderr)
        return 1
    print(json.dumps(r, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
