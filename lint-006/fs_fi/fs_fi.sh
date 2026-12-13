#!/bin/sh
# lint-006 A2: filesystem write fault injection in one local container, --network none, tmpfs work dir.
# Usage: sh lint-006/fs_fi/fs_fi.sh > lint-006/results/fs-fi-006.jsonl
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
IMG=python:3.12-slim
docker image inspect "$IMG" >/dev/null 2>&1 || { echo '{"error":"image not present"}'; exit 1; }
docker run --rm --network none --name dic6-fs-$$ --tmpfs /work:rw,size=8m -v "$HERE":/h:ro "$IMG" python3 -I /h/harness.py /work
