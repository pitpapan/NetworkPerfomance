#!/usr/bin/env python3
"""
Generate the alpha-1 formal schedule from run_matrix.csv (alpha_protocol.md
section 6). Deterministic for a given seed; refuses to overwrite an existing
schedule. Usage: make_formal_schedule.py [--seed 20261130] [--out PATH]

Six rounds (one per repetition). Round r:
  1. main + platform: one block per image L0/L1/L2 (block order drawn from the
     seeded RNG); inside a block the five delays 0/50/100/200/500 in a seeded
     random order (0 ms = the platform cell of that image, the rest = main);
  2. pinning control: a STOCK block and a PINNED block (order drawn), each
     with 50/500 in a drawn order.
Every row is one repetition slot; replacements reuse the slot, never add one.
"""
import argparse
import csv
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)


def build(seed, matrix):
    cells = {(r["config"], int(r["rtt_ms"])): r for r in matrix}
    reps = {int(r["reps"]) for r in matrix}
    assert reps == {6}, reps
    rng = random.Random(seed)
    rows = []
    order = 0
    for rnd in range(1, 7):
        blocks = []
        for img in rng.sample(["L0", "L1", "L2"], 3):
            blocks.append((img, img, rng.sample([0, 50, 100, 200, 500], 5)))
        for cfg in rng.sample(["STOCK", "PINNED"], 2):
            blocks.append((cfg, "L0" if cfg == "PINNED" else cfg, rng.sample([50, 500], 2)))
        for b, (cfg, img, delays) in enumerate(blocks, 1):
            for d in delays:
                c = cells[(cfg, d)]
                order += 1
                rows.append(dict(order=order, round=rnd, block="R%d-B%d-%s" % (rnd, b, cfg),
                                 slot_id="%s-r%d" % (c["cell_id"], rnd), set=c["set"], cell_id=c["cell_id"],
                                 config=cfg, image=img, delay_ms=d, rep=rnd, seed=seed))
    # every cell exactly 6 times, every (cell, rep) once
    from collections import Counter
    cnt = Counter(r["cell_id"] for r in rows)
    assert len(cnt) == 19 and set(cnt.values()) == {6}, cnt
    assert len({r["slot_id"] for r in rows}) == 114
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=20261130)
    ap.add_argument("--out", default=os.path.join(EXP, "formal_schedule.csv"))
    a = ap.parse_args()
    if os.path.exists(a.out):
        print("FATAL: %s exists; the schedule is fixed once generated" % a.out, file=sys.stderr)
        return 1
    matrix = list(csv.DictReader(open(os.path.join(EXP, "run_matrix.csv"))))
    rows = build(a.seed, matrix)
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print("wrote %d slots to %s (seed %d)" % (len(rows), a.out, a.seed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
