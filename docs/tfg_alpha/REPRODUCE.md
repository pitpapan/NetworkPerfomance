> **Superseded (2026-11-30):** this is the historical Alpha version. The current draft and its register, status and reproduction notes are in `docs/tfg_beta/` (`STATUS.md` first); corrections are listed in `docs/tfg_beta/claims.md` and `docs/tfg_evidence/05_invalid_superseded_claims.md` rows 20–31.

# Reproducing the Alpha measurements and analysis

All paths are relative to the repository root unless noted; `BSP` =
`bsp/qemu-vexpress-a9`.

## 0. Regenerate the analysis only (no hardware needed)

```sh
git checkout thesis/alpha
python3 BSP/experiment/scripts/analyse_formal.py        # rewrites docs/tfg_alpha/results/
git diff --stat docs/tfg_alpha/results                    # expect no change
```

The script reads only committed files: the ledger, the collector rows and the raw
attempt directories. It asserts that its trace-derived window counts equal the
collector's in every run.

## 1. Host prerequisites (Ubuntu host)

- `qemu-system-arm` (8.2.2 used), `tmux`, GNU `iperf` 2.x (2.1.9 used),
  `python3`, `iproute2`, `arm-none-eabi-gcc` (13.2.1 used) and `scons`.
- `tap0`, once per host boot. This is a manual privileged step, deliberately not
  automated:

  ```sh
  sudo ip tuntap add dev tap0 mode tap user $USER
  sudo ip link set tap0 up
  sudo ip addr add 192.168.10.1/24 dev tap0
  ```

- The passwordless netem wrapper `/usr/local/sbin/tfg-set-netem <0|50|100|200|500>`.
  It runs `tc qdisc replace dev tap0 root netem delay <d>ms`. For 0 it deletes the
  root qdisc instead.
- The `sd.bin` file in `BSP` (64 MiB; `qemu.sh` creates it).

## 2. Ignored dependency

```sh
BSP/experiment/deps/check_deps.sh --reconstruct   # clones netutils at b77ba3f if absent,
                                                  # applies the tracked 3-hook patch,
                                                  # verifies sha256 0f978aaa...
```

## 3. Firmware images

```sh
BSP/experiment/scripts/build_formal_images.sh L0 L1 L2 STOCK
```

The script refuses to replace an existing build record. To rebuild on another
machine, move `docs/tfg_evidence/raw_logs/formal_alpha/builds/` and
`BSP/experiment/images/` aside first. Identical hashes are expected only with the
same toolchain and tree. If the hashes differ, they are recorded anew, and the
attempts verify against the new record.

## 4. Verify the measurement path

```sh
BSP/experiment/scripts/tests/test_alpha.sh        # 25 checks; uses the readiness attempts as fixtures
```

## 5. Run attempts

```sh
# one attempt, by hand (kind = formal | readiness):
BSP/experiment/scripts/run_formal.sh <run_id> <L0|L1|L2|STOCK|PINNED> <0|50|100|200|500> readiness
BSP/experiment/scripts/record_formal.sh docs/tfg_evidence/raw_logs/formal_alpha/attempts/<run_id>

# the registered campaign (resumes from the ledger; halts on the registered conditions):
python3 BSP/experiment/scripts/run_formal_campaign.py --rounds 1,2,3,4,5,6
python3 BSP/experiment/scripts/run_formal_campaign.py status
```

While a transfer runs, nothing else may run on the host: no builds, no git, no
analysis and no editors. The host is a 2-vCPU VM, and concurrent load reproduces
throughput collapses (`11` N11/R13).

A new campaign in the same checkout continues the existing ledger. To repeat the
campaign from scratch, use a fresh clone. Never delete or overwrite attempt
directories.

## 6. Retrieve the closed queue-count study's raw evidence

Only possible in a clone that contains commit `2733eeb` (local branch
`experiment/queue-count-pilot`):

```sh
git ls-tree -r --name-only 2733eeb docs/tfg_evidence/raw_logs/queue_count_pilot/attempts/
git show 2733eeb:docs/tfg_evidence/raw_logs/queue_count_pilot/attempts/qpilot_A3_1/instr_dump.json
```
