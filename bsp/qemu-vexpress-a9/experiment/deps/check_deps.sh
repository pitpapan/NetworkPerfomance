#!/bin/bash
# Verify (and, with --reconstruct, rebuild) the gitignored dependencies the
# formal campaign needs (open problem N5). Usage:
#   check_deps.sh                 verify only; exit 0 iff everything matches
#   check_deps.sh --reconstruct   if packages/netutils-latest is missing or its
#                                 iperf.c is still upstream, clone/patch it
#
# Recorded identities (2026-11-30, verified against the working copy):
#   netutils upstream commit   b77ba3f80f7ab48f7ec22685d495daa7bbffeb44
#   iperf/iperf.c at upstream  sha256 06fa3a45c2be154906fea00059622e8c68543168c74a99f177c703ba205e20c1
#   iperf/iperf.c formal       sha256 0f978aaa7bbb3e421b3aa9faca4ef72a441b4b6c0a2aa31fb933a56de33a044c
#                              (= upstream + netutils-iperf_upstream-b77ba3f_to_formal.patch,
#                               the three instr hooks; identical to the queue-count study's
#                               "prepilot" state, patch copied from 2733eeb)
# sd.bin is a 64 MiB FAT image (qemu.sh creates it with dd; RT-Thread formats it).
# Nothing in the measured path reads or writes it; its hash is recorded per run
# as identity only. Generated firmware is never committed (see formal_images.md).
set -euo pipefail

DEPS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BSP_DIR="$(cd "$DEPS_DIR/../.." && pwd)"
NETUTILS_DIR="$BSP_DIR/packages/netutils-latest"
IPERF_C="$NETUTILS_DIR/iperf/iperf.c"
PATCH="$DEPS_DIR/netutils-iperf_upstream-b77ba3f_to_formal.patch"
UPSTREAM_URL="https://github.com/RT-Thread-packages/netutils.git"
UPSTREAM_COMMIT="b77ba3f80f7ab48f7ec22685d495daa7bbffeb44"
SHA_UPSTREAM="06fa3a45c2be154906fea00059622e8c68543168c74a99f177c703ba205e20c1"
SHA_FORMAL="0f978aaa7bbb3e421b3aa9faca4ef72a441b4b6c0a2aa31fb933a56de33a044c"

sha() { sha256sum "$1" | awk '{print $1}'; }
fail() { echo "FAIL  $*"; exit 1; }

if [ "${1:-}" = "--reconstruct" ]; then
  if [ ! -d "$NETUTILS_DIR/.git" ]; then
    echo "-- cloning $UPSTREAM_URL into $NETUTILS_DIR"
    git clone -q "$UPSTREAM_URL" "$NETUTILS_DIR"
  fi
  git -C "$NETUTILS_DIR" checkout -q "$UPSTREAM_COMMIT"
  case "$(sha "$IPERF_C")" in
    "$SHA_FORMAL") echo "-- iperf.c already in the formal state" ;;
    "$SHA_UPSTREAM") patch -s -p1 -d "$NETUTILS_DIR" < "$PATCH"; echo "-- applied $PATCH" ;;
    *) fail "iperf.c is neither upstream nor formal ($(sha "$IPERF_C")); refusing to touch it" ;;
  esac
fi

[ -f "$IPERF_C" ] || fail "$IPERF_C missing (run with --reconstruct)"
HEAD="$(git -C "$NETUTILS_DIR" rev-parse HEAD 2>/dev/null || echo none)"
[ "$HEAD" = "$UPSTREAM_COMMIT" ] || fail "netutils HEAD is $HEAD, expected $UPSTREAM_COMMIT"
S="$(sha "$IPERF_C")"
[ "$S" = "$SHA_FORMAL" ] || fail "iperf.c sha256 $S != formal $SHA_FORMAL (upstream would be $SHA_UPSTREAM)"
N="$(grep -c 'instr' "$IPERF_C" || true)"
[ "$N" = "3" ] || fail "iperf.c instr hook count $N, expected 3"
grep -q '^#include "instr.h"' "$IPERF_C" || fail "#include \"instr.h\" missing"
grep -q 'instr_attach_client_socket(sock);' "$IPERF_C" || fail "instr_attach_client_socket missing"
grep -q 'instr_detach_client_socket(sock);' "$IPERF_C" || fail "instr_detach_client_socket missing"
OTHER="$(git -C "$NETUTILS_DIR" status --porcelain | grep -v '^ M iperf/iperf.c$' || true)"
[ -z "$OTHER" ] || fail "other modified/untracked files in netutils: $OTHER"
echo "PASS  netutils $UPSTREAM_COMMIT, iperf.c formal (sha256 $S), 3 instr hooks, no other changes"
if [ -f "$BSP_DIR/sd.bin" ]; then
  echo "INFO  sd.bin sha256 $(sha "$BSP_DIR/sd.bin") size $(stat -c %s "$BSP_DIR/sd.bin")"
else
  echo "INFO  sd.bin missing; create with: dd if=/dev/zero of=sd.bin bs=1024 count=65536 (qemu.sh)"
fi
