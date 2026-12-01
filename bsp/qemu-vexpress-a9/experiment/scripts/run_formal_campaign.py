#!/usr/bin/env python3
"""
alpha-1 formal campaign driver (alpha_protocol.md sections 6 and 9). Small on
purpose: walks experiment/formal_schedule.csv in order, runs one attempt at a
time with run_formal.sh, classifies it with record_formal.sh (the formal
collector), and appends one row per attempt to the append-only ledger
(experiment/formal_attempts.csv for the archived, closed formal_alpha
dataset; raw_logs/<FX_DATASET>/formal_attempts.csv for a new dataset).
Writes the dataset's formal_checkpoint.json after every attempt.

  run_formal_campaign.py [--rounds 1,2] [--max-attempts N] [--dry-run]
  run_formal_campaign.py status
  run_formal_campaign.py selftest

Slot states (from the ledger only; the ledger is never rewritten):
  FILLED            an attempt of the slot is VALID_NORMAL or VALID_ANOMALOUS
  PENDING           no INVALID attempt yet          -> attempt_number 1
  NEEDS_REPLACEMENT exactly one INVALID attempt     -> attempt_number 2 (new run_id)
  EXHAUSTED         two INVALID attempts            -> never attempted again
ABORTED_PREMEASUREMENT rows (no `iperf -c`) are recorded but do not count.
Halts (returns control to the coordinator) on: a slot becoming EXHAUSTED,
3 consecutive INVALID attempts, 2 consecutive ABORTED_PREMEASUREMENT,
a harness/collector failure it cannot classify, or tracked harness code
differing from HEAD. Never replaces an existing run_id or a ledger row.
Orphan attempt directories (an interrupted attempt with no ledger row) are
classified and ledgered first, before any new attempt.
"""
import csv
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
BSP = os.path.dirname(EXP)
ROOT = os.path.dirname(os.path.dirname(BSP))
SCHEDULE = os.path.join(EXP, "formal_schedule.csv")
# Dataset (alpha_protocol.md section 9; same rule as formal_lib.sh). The
# archived alpha-1 campaign `formal_alpha` is closed: status works, no attempt
# is launched. FX_DATASET=<name> keeps a new dataset's ledger, collector rows,
# checkpoint and attempts under docs/tfg_evidence/raw_logs/<name>/.
DATASET = os.environ.get("FX_DATASET", "formal_alpha")
if not re.match(r"^[A-Za-z0-9_]{1,40}$", DATASET):
    sys.exit("FATAL: FX_DATASET must match [A-Za-z0-9_]{1,40}")
CLOSED = DATASET == "formal_alpha"
DSDIR = os.path.join(ROOT, "docs", "tfg_evidence", "raw_logs", DATASET)
LEDGER = os.path.join(EXP, "formal_attempts.csv") if CLOSED else os.path.join(DSDIR, "formal_attempts.csv")
RESULTS = os.path.join(EXP, "results.csv") if CLOSED else os.path.join(DSDIR, "results.csv")
CHECKPOINT = os.path.join(EXP, "formal_checkpoint.json") if CLOSED else os.path.join(DSDIR, "formal_checkpoint.json")
ATTEMPTS = os.path.join(DSDIR, "attempts")
LEDGER_COLS = ["run_id", "slot_id", "cell_id", "set", "config", "delay_ms", "rep", "round", "order",
               "attempt_seq", "attempt_number", "started_utc", "ended_utc", "harness_exit", "outcome",
               "measurement_started", "validity_class", "invalid_reason", "anomaly_reason",
               "goodput_window_mbps", "window_mech_app_limited_pct", "note"]
HARNESS_PATHS = ["bsp/qemu-vexpress-a9/experiment/scripts", "bsp/qemu-vexpress-a9/experiment/deps",
                 "bsp/qemu-vexpress-a9/experiment/alpha_protocol.md",
                 "bsp/qemu-vexpress-a9/experiment/manifest.yaml",
                 "bsp/qemu-vexpress-a9/experiment/run_matrix.csv",
                 "bsp/qemu-vexpress-a9/experiment/formal_schedule.csv",
                 "bsp/qemu-vexpress-a9/applications", "components", "bsp/qemu-vexpress-a9/rtconfig.h",
                 "bsp/qemu-vexpress-a9/.config"]


def run_id_for(slot, seq):
    return "fa_%s_a%d" % (re.sub(r"[^A-Za-z0-9]", "", slot["cell_id"]) + "_r%s" % slot["rep"], seq)


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def append_ledger(row):
    new = not os.path.exists(LEDGER)
    with open(LEDGER, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LEDGER_COLS)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in LEDGER_COLS})


def slot_states(schedule, ledger):
    st = {}
    for s in schedule:
        rows = [r for r in ledger if r["slot_id"] == s["slot_id"]]
        inv = sum(1 for r in rows if r["validity_class"] == "INVALID")
        valid = any(r["validity_class"] in ("VALID_NORMAL", "VALID_ANOMALOUS") for r in rows)
        if valid:
            state = "FILLED"
        elif inv >= 2:
            state = "EXHAUSTED"
        elif inv == 1:
            state = "NEEDS_REPLACEMENT"
        else:
            state = "PENDING"
        st[s["slot_id"]] = dict(state=state, invalid=inv, seq=len(rows))
    return st


def meta_of(adir):
    m = {}
    p = os.path.join(adir, "meta.txt")
    if os.path.exists(p):
        for line in open(p):
            if "=" in line:
                k, v = line.rstrip("\n").split("=", 1)
                m[k] = v
    return m


def result_row(run_id):
    rows = [r for r in read_csv(RESULTS) if r["run_id"] == run_id]
    return rows[-1] if rows else None


def classify(adir, run_id):
    """Record the attempt with the formal collector unless already recorded.
    Returns (validity_class, results_row, note)."""
    m = meta_of(adir)
    if m.get("measurement_started") != "1":
        return "ABORTED_PREMEASUREMENT", None, "aborted before iperf -c: outcome=%s" % m.get("outcome")
    r = result_row(run_id)
    if r is None:
        p = subprocess.run([os.path.join(HERE, "record_formal.sh"), adir], capture_output=True, text=True)
        with open(os.path.join(adir, "record.log"), "w") as f:
            f.write(p.stdout + p.stderr)
        r = result_row(run_id)
        if r is None:
            return None, None, "collector wrote no row (rc=%d): %s" % (p.returncode, (p.stderr or p.stdout)[-300:])
    return r["validity_class"], r, ""


def ledger_row(slot, run_id, seq, attempt_number, adir, vc, r, note, exit_code):
    m = meta_of(adir)
    return dict(run_id=run_id, slot_id=slot["slot_id"], cell_id=slot["cell_id"], set=slot["set"],
                config=slot["config"], delay_ms=slot["delay_ms"], rep=slot["rep"], round=slot["round"],
                order=slot["order"], attempt_seq=seq, attempt_number=attempt_number,
                started_utc=m.get("started_utc", ""), ended_utc=m.get("ended_utc", ""),
                harness_exit=exit_code, outcome=m.get("outcome", ""),
                measurement_started=m.get("measurement_started", ""), validity_class=vc,
                invalid_reason=(r or {}).get("invalid_reason", "")[:400],
                anomaly_reason=(r or {}).get("anomaly_reason", "")[:200],
                goodput_window_mbps=(r or {}).get("goodput_window_mbps", ""),
                window_mech_app_limited_pct=(r or {}).get("window_mech_app_limited_pct", ""), note=note)


def harness_clean():
    p = subprocess.run(["git", "-C", ROOT, "status", "--porcelain", "--untracked-files=all", "--"] + HARNESS_PATHS,
                       capture_output=True, text=True)
    return p.stdout.strip()


def write_checkpoint(schedule, ledger, halted=None):
    st = slot_states(schedule, ledger)
    by = {}
    for s in schedule:
        by.setdefault(s["cell_id"], []).append(st[s["slot_id"]]["state"])
    cp = dict(updated_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              slots_total=len(schedule),
              filled=sum(1 for v in st.values() if v["state"] == "FILLED"),
              pending=sum(1 for v in st.values() if v["state"] == "PENDING"),
              needs_replacement=[k for k, v in st.items() if v["state"] == "NEEDS_REPLACEMENT"],
              exhausted=[k for k, v in st.items() if v["state"] == "EXHAUSTED"],
              attempts=len(ledger),
              invalid=[dict(run_id=r["run_id"], reason=r["invalid_reason"][:200]) for r in ledger
                       if r["validity_class"] == "INVALID"],
              anomalous=[dict(run_id=r["run_id"], reason=r["anomaly_reason"][:160]) for r in ledger
                         if r["validity_class"] == "VALID_ANOMALOUS"],
              aborted=[r["run_id"] for r in ledger if r["validity_class"] == "ABORTED_PREMEASUREMENT"],
              per_cell={c: "%d/6 filled" % v.count("FILLED") for c, v in sorted(by.items())},
              halted=halted)
    if CLOSED:
        return cp                  # the archived campaign's checkpoint is not rewritten
    os.makedirs(os.path.dirname(CHECKPOINT), exist_ok=True)
    with open(CHECKPOINT, "w") as f:
        json.dump(cp, f, indent=1)
    return cp


def reconcile_orphans(schedule, ledger):
    known = {r["run_id"] for r in ledger}
    by_slot = {s["slot_id"]: s for s in schedule}
    added = 0
    if not os.path.isdir(ATTEMPTS):
        return 0
    for d in sorted(os.listdir(ATTEMPTS)):
        adir = os.path.join(ATTEMPTS, d)
        # attempt directories only: <run_id>.driver.log files live beside them
        if not d.startswith("fa_") or d in known or not os.path.isdir(adir):
            continue
        m = meta_of(adir)
        slot = by_slot.get(m.get("slot_id"))
        if slot is None:
            raise SystemExit("orphan %s has no schedule slot (%r); coordinator decision needed" % (d, m.get("slot_id")))
        vc, r, note = classify(adir, d)
        if vc is None:
            raise SystemExit("orphan %s could not be classified: %s" % (d, note))
        seq = int(re.search(r"_a(\d+)$", d).group(1))
        row = ledger_row(slot, d, seq, m.get("attempt_number", ""), adir, vc, r,
                         "orphan reconciled (interrupted or unledgered attempt)", m.get("harness_exit_code", ""))
        append_ledger(row)
        ledger.append({k: str(v) for k, v in row.items()})
        added += 1
    return added


def campaign(rounds=None, max_attempts=None, dry=False):
    if CLOSED:
        print("HALT: dataset formal_alpha (the archived alpha-1 campaign) is closed; "
              "set FX_DATASET=<new name> to collect a new dataset")
        return 2
    os.makedirs(ATTEMPTS, exist_ok=True)
    schedule = read_csv(SCHEDULE)
    ledger = read_csv(LEDGER)
    if not dry:
        dirty = harness_clean()
        if dirty:
            print("HALT: harness files differ from HEAD:\n" + dirty)
            return 2
        n = reconcile_orphans(schedule, ledger)
        if n:
            print("reconciled %d orphan attempt(s)" % n)
    consec_invalid = consec_abort = 0
    done = 0
    for slot in schedule:
        if rounds and int(slot["round"]) not in rounds:
            continue
        while True:
            st = slot_states(schedule, ledger)[slot["slot_id"]]
            if st["state"] in ("FILLED", "EXHAUSTED"):
                break
            if max_attempts is not None and done >= max_attempts:
                write_checkpoint(schedule, ledger)
                print("stopping: --max-attempts %d reached" % max_attempts)
                return 0
            seq = st["seq"] + 1
            attempt_number = st["invalid"] + 1
            rid = run_id_for(slot, seq)
            adir = os.path.join(ATTEMPTS, rid)
            if os.path.exists(adir):
                print("HALT: %s already exists but has no ledger row" % adir)
                return 2
            print("[%s] slot %s (order %s, %s %sms) attempt_number %d -> %s"
                  % (time.strftime("%H:%M:%S"), slot["slot_id"], slot["order"], slot["config"],
                     slot["delay_ms"], attempt_number, rid), flush=True)
            if dry:
                return 0
            p = subprocess.run([os.path.join(HERE, "run_formal.sh"), rid, slot["config"], slot["delay_ms"],
                                "formal", slot["slot_id"], str(attempt_number), slot["rep"]],
                               capture_output=True, text=True)
            with open(os.path.join(ATTEMPTS, rid + ".driver.log"), "w") as f:
                f.write(p.stdout + p.stderr)
            done += 1
            vc, r, note = classify(adir, rid)
            if vc is None:
                append_ledger(ledger_row(slot, rid, seq, attempt_number, adir, "UNCLASSIFIED", None, note, p.returncode))
                write_checkpoint(schedule, read_csv(LEDGER), halted="unclassifiable attempt %s" % rid)
                print("HALT: %s: %s" % (rid, note))
                return 2
            row = ledger_row(slot, rid, seq, attempt_number, adir, vc, r, note, p.returncode)
            append_ledger(row)
            ledger.append({k: str(v) for k, v in row.items()})
            print("   -> %s %s %s" % (vc, r.get("goodput_window_mbps", "") if r else "",
                                       (r or {}).get("invalid_reason", "")[:160]), flush=True)
            if vc == "ABORTED_PREMEASUREMENT":
                consec_abort += 1
                if consec_abort >= 2:
                    write_checkpoint(schedule, ledger, halted="2 consecutive pre-measurement aborts")
                    print("HALT: 2 consecutive pre-measurement aborts")
                    return 2
                continue
            consec_abort = 0
            if vc == "INVALID":
                consec_invalid += 1
                if slot_states(schedule, ledger)[slot["slot_id"]]["state"] == "EXHAUSTED":
                    write_checkpoint(schedule, ledger, halted="slot %s EXHAUSTED (second INVALID)" % slot["slot_id"])
                    print("HALT: slot %s EXHAUSTED" % slot["slot_id"])
                    return 2
                if consec_invalid >= 3:
                    write_checkpoint(schedule, ledger, halted="3 consecutive INVALID attempts")
                    print("HALT: 3 consecutive INVALID attempts")
                    return 2
            else:
                consec_invalid = 0
            write_checkpoint(schedule, ledger)
            time.sleep(2)
    write_checkpoint(schedule, ledger)
    print("schedule segment complete")
    return 0


def status():
    cp = write_checkpoint(read_csv(SCHEDULE), read_csv(LEDGER))
    print(json.dumps({k: cp[k] for k in ("filled", "pending", "needs_replacement", "exhausted", "attempts")}))
    return 0


def selftest():
    ok = True

    def chk(name, got, want):
        nonlocal ok
        good = got == want
        ok &= good
        print("%s %s got=%r want=%r" % ("OK  " if good else "FAIL", name, got, want))

    sch = [dict(slot_id="A-r1", cell_id="P1-L0-050", rep="1"), dict(slot_id="B-r1", cell_id="P1-L0-100", rep="1")]
    L = []
    chk("pending", slot_states(sch, L)["A-r1"], dict(state="PENDING", invalid=0, seq=0))
    L.append(dict(slot_id="A-r1", validity_class="ABORTED_PREMEASUREMENT"))
    chk("abort_does_not_count", slot_states(sch, L)["A-r1"]["state"], "PENDING")
    chk("abort_advances_seq", slot_states(sch, L)["A-r1"]["seq"], 1)
    L.append(dict(slot_id="A-r1", validity_class="INVALID"))
    chk("one_invalid_needs_replacement", slot_states(sch, L)["A-r1"]["state"], "NEEDS_REPLACEMENT")
    L.append(dict(slot_id="A-r1", validity_class="INVALID"))
    chk("two_invalid_exhausted", slot_states(sch, L)["A-r1"]["state"], "EXHAUSTED")
    L.append(dict(slot_id="B-r1", validity_class="VALID_ANOMALOUS"))
    chk("anomalous_fills", slot_states(sch, L)["B-r1"]["state"], "FILLED")
    import tempfile
    global ATTEMPTS
    saved, ATTEMPTS = ATTEMPTS, tempfile.mkdtemp()
    open(os.path.join(ATTEMPTS, "fa_X_r1_a1.driver.log"), "w").write("log")
    chk("driver_log_is_not_an_orphan", reconcile_orphans(sch, []), 0)
    ATTEMPTS = saved
    chk("run_id_shape", run_id_for(dict(cell_id="PN-STK-050", rep="3"), 2), "fa_PNSTK050_r3_a2")
    chk("run_id_len_ok", len(run_id_for(dict(cell_id="PN-STK-050", rep="3"), 2)) <= 31, True)
    print("CAMPAIGN_SELFTEST %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main():
    a = sys.argv[1:]
    if a and a[0] == "selftest":
        return selftest()
    if a and a[0] == "status":
        return status()
    rounds = None
    maxa = None
    dry = "--dry-run" in a
    if "--rounds" in a:
        rounds = [int(x) for x in a[a.index("--rounds") + 1].split(",")]
    if "--max-attempts" in a:
        maxa = int(a[a.index("--max-attempts") + 1])
    return campaign(rounds, maxa, dry)


if __name__ == "__main__":
    sys.exit(main())
