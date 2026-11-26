Pilot firmware images are written here by `../scripts/build_image.sh <id>` as `<id>.elf`.
They are gitignored (`*.elf`); their sha256, build log, macro dump and link checks are
tracked in `docs/tfg_evidence/raw_logs/queue_count_pilot/builds/<id>/`, and every script
that uses an image verifies it against that record first.
