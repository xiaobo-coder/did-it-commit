#!/bin/sh
# Fault injection on redis SET (revision 3). One local container, no network (--network none), image redis:6.2-alpine
# (already present locally; nothing is downloaded). For each pre-state of key k (absent, another value w, the same
# value v) and each hidden history (committed with the reply lost: SET is sent and its reply discarded by the
# client; dropped: nothing is sent), it records what the redis MCP server's read tools would show: get k and
# list (KEYS *). It then applies a blind retry (SET k v) and reads again. INFO commandstats is recorded as a
# server-side counter that the MCP tools do not expose. Output: JSON lines on stdout.
# Usage: sh lint-005/redis-fi.sh > lint-005/redis-fi-005.jsonl
set -eu
IMG=redis:6.2-alpine
NAME=dic-redis-fi-$$
docker image inspect "$IMG" >/dev/null 2>&1 || { echo '{"error":"image not present; not downloading"}'; exit 1; }
docker run -d --rm --network none --name "$NAME" "$IMG" redis-server --save '' --appendonly no >/dev/null
trap 'docker stop "$NAME" >/dev/null 2>&1 || true' EXIT
i=0; while ! docker exec "$NAME" redis-cli PING >/dev/null 2>&1; do i=$((i+1)); [ $i -gt 50 ] && exit 1; sleep 0.2; done
docker exec -i "$NAME" sh -s <<'IN'
set -eu
R() { redis-cli --raw "$@"; }
for trial in 1 2 3; do
 for pre in absent other same; do
  for hist in committed dropped; do
   R FLUSHALL >/dev/null; R CONFIG RESETSTAT >/dev/null
   case $pre in other) R SET k w >/dev/null;; same) R SET k v >/dev/null;; esac
   R CONFIG RESETSTAT >/dev/null
   if [ $hist = committed ]; then R SET k v >/dev/null; fi   # the reply is discarded: the agent sees a timeout
   g1=$(R GET k); l1=$(R KEYS '*' | tr '\n' ' '); c1=$(R INFO commandstats | grep -c '^cmdstat_set:' || true)
   R SET k v >/dev/null                                      # blind retry with the same value
   g2=$(R GET k)
   printf '{"trial":%s,"pre":"%s","history":"%s","get":"%s","list":"%s","set_counter_present":%s,"get_after_retry":"%s"}\n' \
     $trial $pre $hist "$g1" "$l1" "$c1" "$g2"
  done
 done
done
IN
docker exec "$NAME" redis-server --version | sed 's/"/\\"/g' | awk '{printf "{\"server\":\"%s\"}\n", $0}'
