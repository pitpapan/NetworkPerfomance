# Provenance of the copied queue-count study records

These files are **byte-identical copies** of the closed exploratory queue-count
study's reports and processed outputs, taken on 2026-11-30 from commit
`2733eebc19f885938d20e7d7054b99cdeb969ec2` ("docs: queue-count study final
evidence audit -- wording corrections K1-K12, study concluded") on the local
branch `experiment/queue-count-pilot`. That commit is **not on any remote**
as of 2026-11-30 (`git branch -r --contains 2733eeb` is empty).

They are copied, not merged: the study's firmware (gated `qpilot` hooks in
`tcp_out.c`/`api_msg.c`, `qpilot_diag.c`), 32-byte workload, segment-pool
setting (`MEMP_NUM_TCP_SEG=96`), queue diagnostics and GO/STOP logic are
**not** part of the Alpha formal campaign and are not present in this branch.

## Status carried over unchanged

- Original 8-attempt screen (protocol v1 + A01 + A02): verdict **INCONCLUSIVE**
  (`processed/summary.json`, `"verdict": "INCONCLUSIVE"`).
- Supplementary 4096-B comparison: both attempts **INVALID**
  (`supplementary_4096/results.csv`).
- None of these attempts is a formal repetition of the Alpha campaign.

## Paths inside these files

Every path quoted inside these files (`experiment/exploratory/queue-count/...`,
`docs/tfg_evidence/raw_logs/queue_count_pilot/...`, `scripts/*.py`) is a path
**at commit `2733eeb`**, not in this checkout. Raw per-attempt evidence
(console logs, `instr.trace`, `qdiag.trace`, `host_iperf.csv`, `hostmon.csv`,
`meta.txt`) was not copied. Retrieve any of it with, for example:

    git show 2733eeb:docs/tfg_evidence/raw_logs/queue_count_pilot/attempts/qpilot_A3_1/instr_dump.json
    git show 2733eeb:docs/tfg_evidence/raw_logs/queue_count_pilot/attempts/qpilot_A3_1/meta.txt
    git ls-tree -r --name-only 2733eeb docs/tfg_evidence/raw_logs/queue_count_pilot/attempts/

This works only in a clone that contains `2733eeb` (this local repository,
or any clone after the branch is pushed). Losing that branch loses the raw
evidence behind these reports; the copies here would then be the only record.

## Byte-identity record (sha256 of each copied file, equal at `2733eeb` and here)

| File (relative to this directory; source = `bsp/qemu-vexpress-a9/experiment/exploratory/queue-count/<file>` at `2733eeb`) | sha256 |
|---|---|
| `analysis.md` | `e54fef19a7a2eefe3f68cd4d720433cae17a16c85258a7643b5206ddc1412e40` |
| `final_audit.md` | `e8f154b3cc4a732e2744f7e663090cb8ddfbac43f3953f8bcd3670059d66ebf9` |
| `processed/qpilot_A1_1.gate.json` | `16aa0482c81ccd5af62992e1df72c288f28a7874abbcf9bdafa68f26fae9a135` |
| `processed/qpilot_A1_1.metrics.json` | `4efcf0dc4585e751480a2bbb1550b7fdb1a11a6174351b7300fd6c33bffff2b5` |
| `processed/qpilot_A1_2.gate.json` | `89f8eb215221f540a3aaf8945e81e230714d11ba321fea32744e388b5f914d17` |
| `processed/qpilot_A1_2.metrics.json` | `2fda06fb5dc13cfee0c38ebc38be6e97802c1a053929015b9dc86c911acd9c81` |
| `processed/qpilot_A2_1.gate.json` | `feb5e9accbcbb760e32e55dccad64b38148a2a3fedf4ea0659008b1e1ce2b05e` |
| `processed/qpilot_A2_1.metrics.json` | `1d4d1c9133dc3af2bcfc781625fcb168a801e7d01d2fcdaf0877bca7aed49904` |
| `processed/qpilot_A2_2.gate.json` | `823e7d707c43edf49ef5f15b321d29d278d9bac20e246d82662623cbbcef2d91` |
| `processed/qpilot_A2_2.metrics.json` | `adb4aba909c7a74eddc9d82aad1107e9a7758c056adfd9c7e9e2aa266db80933` |
| `processed/qpilot_A3_1.gate.json` | `766b70d94573d8fa19c6135edec77ef4dd6ec6dafa98f79b16881e551763c856` |
| `processed/qpilot_A3_1.metrics.json` | `36c52a7bb963da2471af3e440a1f886949343d1938ed02a69359219401efaac2` |
| `processed/qpilot_A3_2.gate.json` | `13d0e411d37c1c9196bdacf1a51a96e938daa9ffd8dce65b83aa64894adf4ae2` |
| `processed/qpilot_A3_2.metrics.json` | `8d27dbf7a4e38111517f0ed5ac43715caef9c91c1b916f180a85aea9772c81cb` |
| `processed/qpilot_A4_1.gate.json` | `d784b18183933562566e9dd9f82ad33101b29b70746d320da49bb00f9371fec2` |
| `processed/qpilot_A4_1.metrics.json` | `c1c8a3e3c7f4cb8bb533027077512f248cb277b62a9a4c8e6750365dd3f0914d` |
| `processed/qpilot_A4_2.gate.json` | `d155bffbc07a83436bc643a5413655c130dc496296fcdad61f2d98405aa8c258` |
| `processed/qpilot_A4_2.metrics.json` | `e953e389c009eacaace859c1747e630f6b53619230ec90ff85dcde9ca285c3be` |
| `processed/qpilot_smoke_A3.gate.json` | `025c5a1bce33dcd8187ebddcbde0e39ffe02a0200a36e42b5c04f5707f7bee81` |
| `processed/qpilot_smoke_A3.metrics.json` | `19719b4ce7fe18b51104118dbe1ba413b71d5fdcaacadd492e97617fa6e1144d` |
| `processed/summary.json` | `d9d2922ec34c49a0ec277c9a85f186ee4e0454475da7777bd159cc937515ad0c` |
| `protocol_amendment_01.md` | `1198fea0c02a938d9b665e8f83a468aba9b83f45aff225594449987764316bdb` |
| `protocol_amendment_02.md` | `8ab4b875d0c3956ff3fdae258aeb7d4b1125bb1adfb088f17d0e46edb18f81db` |
| `protocol.md` | `c445a058e8e88342963911933987f7fe79e70444cd43a8654d8e52332eba5d32` |
| `README.md` | `f794e56fb2c2313b8a298feb06c72693aab9a83f067bf0ddf14c66adc4561abf` |
| `results.csv` | `fd6b2f770bb6856c7d31ecf5807cbf3ee68874f29939c1de9fd3007193daad7f` |
| `schedule.csv` | `74665dccb04c8d9faab528d3059acc7c21a8def11aa34cc29066dea202d31e22` |
| `supplementary_4096/analysis.md` | `3153c212b834d66c624a7c716f98174bb82d3b23d5a465fcccaf2d2c961f6ed0` |
| `supplementary_4096/processed/qpilot_sup_A1_1.gate.json` | `a8e92d6a2a853face3e26353364b5198d611c80a1a43acc75cfcc28b97b439f8` |
| `supplementary_4096/processed/qpilot_sup_A1_1.metrics.json` | `dbda68158f4dc08db10baca661b46a9f923ff43c80d54a3850376ee10eb3bb23` |
| `supplementary_4096/processed/qpilot_sup_A2_1.gate.json` | `0d3e1b37b0192246d32149ebf6a19c0b1e50ebfbab89e37c9b8d6dcd28834d88` |
| `supplementary_4096/processed/qpilot_sup_A2_1.metrics.json` | `a418dcb62a2c78d9d055db5b1d1b720d53b4798b73a2fd36892a4482821512b1` |
| `supplementary_4096/processed/summary.json` | `028441579287325bf74be950d92290e1d0902b03aa312ca9af58447af9fefd6d` |
| `supplementary_4096/protocol.md` | `752c7f0a8d1766f55ce3f9b3156268f811ef8ecd5475f0ffae27c43d2f1ebde1` |
| `supplementary_4096/results.csv` | `b63555481b24d3976d3e4a5734de3b57606e831dd317d6b372e980bd976aa2bb` |
| `supplementary_4096/schedule.csv` | `6c5bc718e01ea3e4174d6655ceba9b837075c23ed89942c6da42a152e7bfd44b` |
