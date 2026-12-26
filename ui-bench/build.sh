#!/usr/bin/env bash
# Builds an optimized binary at build/ui-bench. `./build.sh run [--animate]` also runs it.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build

# The directory that CONTAINS the skald/ folder.
SKALD_ROOT="vendor/Skald"

odin build . \
    -collection:gui="${SKALD_ROOT}" \
    -o:speed \
    -out:build/ui-bench

if [[ "${1:-}" == "run" ]]; then
    shift
    exec ./build/ui-bench "$@"
fi
