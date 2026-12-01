# Reproducing the analysis, and collecting a new dataset

Paths are relative to the repository root; `BSP` = `bsp/qemu-vexpress-a9`,
`S` = `BSP/experiment/scripts`. Supersedes `docs/tfg_alpha/REPRODUCE.md`, whose
"fresh clone" advice was wrong: a clone carries the complete `alpha-1` ledger, so the
campaign driver would find all 114 slots filled.

There are two different activities. **Replaying** recomputes every published number from
the archived raw evidence and needs no emulator, network or privileges. **Collecting a new
dataset** runs new transfers; it produces new evidence under protocol `alpha-1.1` and never
writes into the archived `alpha-1` dataset, which is closed.

## A. Replay the archived analysis (no QEMU, no network)

```sh
git clone https://github.com/pitpapan/NetworkPerfomance.git && cd NetworkPerfomance
git checkout thesis/alpha
python3 S/analyse_formal.py                     # rewrites docs/tfg_alpha/results/
git diff --stat docs/tfg_alpha/results           # expect no change
python3 S/phase0_sampler_cost.py > docs/tfg_alpha/results/phase0_sampler_cost.md
git diff --stat docs/tfg_alpha/results           # still no change
S/tests/test_alpha.sh                            # 34 checks on archived fixtures (~20 s)
python3 S/run_formal_campaign.py status          # 114/114 filled; read-only for alpha-1
```

`analyse_formal.py` reads only committed files (ledger `BSP/experiment/formal_attempts.csv`,
collector rows `BSP/experiment/results.csv`, raw attempts under
`docs/tfg_evidence/raw_logs/formal_alpha/attempts/`) and asserts that its trace-derived
window counts equal the collector's in every run. The figures are SVG with concrete
colours; any SVG viewer or converter renders them.

To re-classify the archived attempts with the current collector without touching the
archive, write to scratch files:

```sh
export COLLECT_RESULTS_DIR=$(mktemp -d)
for r in $(cut -d, -f1 BSP/experiment/formal_attempts.csv | tail -n +2); do
  S/record_formal.sh docs/tfg_evidence/raw_logs/formal_alpha/attempts/$r "$COLLECT_RESULTS_DIR/results.csv"
done   # every recorded column except `notes` should match BSP/experiment/results.csv
       # (notes gain guest_host_conn_check=not_recorded_alpha-1); the 0-ms netem gate
       # compares with the host's default qdisc, so run this on a host whose
       # /proc/sys/net/core/default_qdisc is fq_codel, as on the measurement host
```

**Closed queue-count study.** Its raw evidence is on the remote branch
`experiment/queue-count-pilot` at commit `2733eeb` (copies of its reports, with provenance,
are in `docs/tfg_alpha/queue_count_study/`):

```sh
git fetch origin experiment/queue-count-pilot
git ls-tree -r --name-only 2733eeb docs/tfg_evidence/raw_logs/queue_count_pilot/attempts/
git show 2733eeb:docs/tfg_evidence/raw_logs/queue_count_pilot/attempts/qpilot_A3_1/instr_dump.json
git show 2733eeb:bsp/qemu-vexpress-a9/experiment/exploratory/queue-count/final_audit.md
```

Its verdict is `INCONCLUSIVE` and its two supplementary attempts are `INVALID`; none of its
attempts is a formal repetition.

**PDF of the draft.** `docs/tfg_beta/build_pdf.py` rebuilds
`docs/tfg_beta/thesis_beta.pdf` from the Markdown and the SVG figures (needs Python with
`pypandoc_binary`, `weasyprint` and `cairosvg`; the script states how it was built here).

## B. Collect a new dataset (protocol `alpha-1.1`)

### B.1 Host prerequisites (Ubuntu host)

- `qemu-system-arm` (8.2.2 used), `tmux`, GNU `iperf` 2.x (2.1.9 used), `python3`,
  `iproute2`, `arm-none-eabi-gcc` (13.2.1 used) and `scons`.
- `tap0`, once per host boot (manual, privileged; deliberately not automated):

  ```sh
  sudo ip tuntap add dev tap0 mode tap user $USER
  sudo ip link set tap0 up
  sudo ip addr add 192.168.10.1/24 dev tap0
  ```

- The passwordless netem wrapper `/usr/local/sbin/tfg-set-netem <0|50|100|200|500>`. It runs
  `tc qdisc replace dev tap0 root netem delay <d>ms`; for 0 it deletes the root qdisc.
- `BSP/sd.bin` (64 MiB; `BSP/qemu.sh` creates it).

### B.2 Ignored dependency

```sh
BSP/experiment/deps/check_deps.sh --reconstruct   # clones netutils at b77ba3f if absent,
                                                  # applies the tracked 3-hook patch,
                                                  # verifies sha256 0f978aaa...
```

### B.3 Verify the harness, then choose a dataset and build its images

```sh
env -u FX_DATASET S/tests/test_alpha.sh   # fixtures belong to the archived dataset
export FX_DATASET=beta_rerun_1        # any new name matching [A-Za-z0-9_]{1,40}
S/build_formal_images.sh L0 L1 L2 STOCK
```

The test suite also pins `FX_DATASET=formal_alpha` itself, so an exported dataset name can
never turn its checks into live attempts.

Build records go to `docs/tfg_evidence/raw_logs/$FX_DATASET/builds/`, images to
`BSP/experiment/images/$FX_DATASET/` (ignored by git). The archived `alpha-1` build records
are never touched; with `FX_DATASET` unset (= `formal_alpha`) the build script, the runner
and the driver refuse to run. Identical hashes to the archived images are expected only
with the same toolchain and tree; different hashes are recorded for the new dataset and the
attempts verify against them.

### B.4 Two readiness runs

```sh
S/run_formal.sh ready_L2_000_1 L2 0 readiness
S/record_formal.sh docs/tfg_evidence/raw_logs/$FX_DATASET/attempts/ready_L2_000_1
S/run_formal.sh ready_L2_500_1 L2 500 readiness
S/record_formal.sh docs/tfg_evidence/raw_logs/$FX_DATASET/attempts/ready_L2_500_1
```

Both readiness rows (`raw_logs/$FX_DATASET/readiness_results.csv`) must show
`guest_host_conn_check=match:<port>:<state>` in their notes. That gate (`alpha_protocol.md`
§9) has been fixture-tested only; this is its first live use. A failed readiness run allows
one targeted correction and one repeat (§8 of the protocol).

### B.5 The campaign

```sh
python3 S/run_formal_campaign.py --rounds 1,2,3,4,5,6   # resumes from this dataset's ledger
python3 S/run_formal_campaign.py status
```

While a transfer runs, nothing else may run on the host: no builds, no git, no analysis,
no editors. The host is a 2-vCPU VM, and concurrent load reproduces throughput collapses
(`11` N11/R13). Never delete or overwrite attempt directories.

### B.6 Analyse the new dataset

```sh
python3 S/analyse_formal.py --dataset $FX_DATASET --out docs/tfg_evidence/raw_logs/$FX_DATASET/analysis
```

A new dataset is new evidence under `alpha-1.1`. It is not pooled with, and is not a
replication of, the 114 `alpha-1` attempts unless a later, explicit analysis argues that
the two are comparable.
