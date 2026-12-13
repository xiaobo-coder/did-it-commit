#!/bin/sh
# lint-006 A3 (optional): queue append (RPUSH) fault injection on redis:6.2-alpine, one container, --network none.
# Cells: m unique; m already queued; m unique with a hidden concurrent writer that may push the same m.
# Histories: committed_lost (RPUSH sent, reply discarded: timeout) and dropped (nothing sent).
# Agent-visible read: LRANGE q 0 -1 (the agent read the queue before the call). Output: JSON lines.
# Usage: sh lint-006/kv_fi/kv_fi.sh > lint-006/results/kv-fi-006.jsonl
set -eu
IMG=redis:6.2-alpine; NAME=dic6-redis-$$
docker image inspect "$IMG" >/dev/null 2>&1 || { echo '{"error":"image not present"}'; exit 1; }
docker run -d --rm --network none --name "$NAME" "$IMG" redis-server --save '' --appendonly no >/dev/null
trap 'docker stop "$NAME" >/dev/null 2>&1 || true' EXIT
i=0; while ! docker exec "$NAME" redis-cli PING >/dev/null 2>&1; do i=$((i+1)); [ $i -gt 50 ] && exit 1; sleep 0.2; done
docker exec -i "$NAME" sh -s <<'IN'
set -eu
R() { redis-cli --raw "$@"; }
for trial in 1 2 3 4 5 6 7 8 9 10; do
 for cell in unique queued concurrent; do
  for cc in 0 1; do
   [ $cell != concurrent ] && [ $cc = 1 ] && continue
   for hist in committed_lost dropped; do
    R FLUSHALL >/dev/null
    R RPUSH q a >/dev/null
    [ $cell = queued ] && R RPUSH q m >/dev/null
    before=$(R LRANGE q 0 -1 | tr '\n' ' ')
    [ $hist = committed_lost ] && R RPUSH q m >/dev/null      # reply discarded: the agent sees a timeout
    [ $cc = 1 ] && R RPUSH q m >/dev/null                     # hidden concurrent writer, same message
    after=$(R LRANGE q 0 -1 | tr '\n' ' ')
    rlen=$(R RPUSH q m)                                       # blind retry; its reply is the new length
    printf '{"trial":%s,"cell":"%s","concurrent":%s,"history":"%s","before":"%s","read":"%s","retry_reply":"%s"}\n' \
      $trial $cell $cc $hist "$before" "$after" "$rlen"
   done
  done
 done
done
IN
docker exec "$NAME" redis-server --version | awk '{printf "{\"server\":\"%s %s\"}\n", $1" "$2, $3}'
