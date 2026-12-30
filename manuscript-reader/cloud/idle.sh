#!/bin/bash
# Stops the rented machine when nobody has used the reader for an hour, so that it costs no more.
#   bash idle.sh [seconds]        runs/used is touched by the reader at every use (reader/outside.py)
LIMIT=${1:-${READER_IDLE:-3600}}
HERE=$(dirname "$(readlink -f "$0")")
for v in RUNPOD_POD_ID RUNPOD_API_KEY; do                       # the machine's own key; a session over SSH does not have it
  [ -n "${!v}" ] || export "$v=$(tr '\0' '\n' < /proc/1/environ | sed -n "s/^$v=//p")"
done
began=$(date +%s)
while sleep 30; do
  last=$(stat -c %Y "$HERE/runs/used" 2>/dev/null || echo 0)
  [ "$last" -gt "$began" ] || last=$began
  quiet=$(( $(date +%s) - last ))
  [ "$quiet" -ge "$LIMIT" ] || continue
  echo "$(date -u +%FT%TZ) nobody for $quiet s: stopping"
  curl -sS -m 60 -H "Authorization: Bearer $RUNPOD_API_KEY" -H 'Content-Type: application/json' https://api.runpod.io/graphql \
    -d "{\"query\":\"mutation { podStop(input: {podId: \\\"$RUNPOD_POD_ID\\\"}) { id desiredStatus } }\"}" | cut -c1-300
  sleep 60                                                       # still here: the first way did not work
  timeout 60 runpodctl stop pod "$RUNPOD_POD_ID" 2>&1 | tail -1
  sleep 240
done
