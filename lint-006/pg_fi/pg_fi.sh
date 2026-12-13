#!/bin/sh
# lint-006 A1: PostgreSQL fault injection. Two local containers, both --network none; the client reaches the
# server only through its Unix socket on a throwaway named volume. Nothing is downloaded. The password is a
# throwaway value the image entrypoint requires; the image's default local (Unix socket) trust rule is used.
# Usage: sh lint-006/pg_fi/pg_fi.sh > lint-006/results/pg-fi-006.jsonl
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
PGIMG=postgres:16; PYIMG=python:3.12-slim
for i in $PGIMG $PYIMG; do docker image inspect "$i" >/dev/null 2>&1 || { echo "{\"error\":\"$i not present\"}"; exit 1; }; done
VOL=dic6-pgsock-$$; PGN=dic6-pg-$$
docker volume create "$VOL" >/dev/null
trap 'docker rm -f "$PGN" >/dev/null 2>&1 || true; docker volume rm "$VOL" >/dev/null 2>&1 || true' EXIT
docker run -d --name "$PGN" --network none -e POSTGRES_PASSWORD=throwaway-local-only \
  -v "$VOL":/var/run/postgresql "$PGIMG" >/dev/null
i=0; until docker logs "$PGN" 2>&1 | grep -q 'init process complete'; do i=$((i+1)); [ $i -gt 200 ] && exit 1; sleep 0.3; done
i=0; until docker exec "$PGN" pg_isready -q -h /var/run/postgresql 2>/dev/null; do i=$((i+1)); [ $i -gt 100 ] && exit 1; sleep 0.3; done
docker run --rm --network none -v "$VOL":/var/run/postgresql -v "$HERE":/h:ro "$PYIMG" python3 -I /h/harness.py
