#!/bin/bash
# Keeps what changed online: every file that differs from the packed reader goes, in one tar, to the shared storage.
# Two tars take turns and "last" names the whole one, so a save that is cut off never costs the one before it.
STORE=${STORE:-/store}; M=/workspace/moon; K=$STORE/kept
[ -d "$STORE/packed" ] || exit 0                                 # not a machine of this kind
[ -f $M/runs/woke ] || { echo "not awake yet: nothing to save"; exit 0; }
exec 9> /tmp/save.lock; flock -w 600 9 || exit 1
export LC_ALL=C; cd /workspace; mkdir -p $K /tmp/save && rm -rf /tmp/save/*
list() {                                                         # a database keeps its newest changes in a file beside it (-wal)
  { find moon/data moon/models moon/pics moon/cache -type f -newer moon/runs/packed ! -name '*.part' ! -name '*-wal' ! -name '*-shm' ! -name '*-journal' ! -path 'moon/data/pages/*.bin'
    find moon/data -type f -name '*.db-wal' -size +0 -newer moon/runs/packed | sed 's/-wal$//'; } 2>/dev/null | LC_ALL=C sort -u
}
list > /tmp/save/all
comm -23 moon/runs/manifest <(find moon/data moon/models moon/pics moon/cache -type f 2>/dev/null | LC_ALL=C sort) > /tmp/save/gone      # deleted online
sum=$(cat /tmp/save/gone - < <(xargs -d '\n' -r stat -c '%n %s %Y' < <(cat /tmp/save/all; find moon/data -name '*.db-wal' -size +0)) | sha256sum | cut -d' ' -f1)
[ "$sum" != "$(cat /tmp/saved 2>/dev/null)" ] || exit 0          # as it was at the last save
# A database is copied by SQLite itself, whole even while it is written to.
mkdir -p /tmp/save/tree/moon/runs; cp /tmp/save/gone /tmp/save/tree/moon/runs/gone
while IFS= read -r f; do
  mkdir -p "/tmp/save/tree/$(dirname "$f")"
  case "$f" in
    *.db) /workspace/moon-programs/python/bin/python - "$f" "/tmp/save/tree/$f" <<'P' || exit 1
import sqlite3, sys
a, b = sqlite3.connect(sys.argv[1], timeout=60), sqlite3.connect(sys.argv[2])
a.backup(b); b.close()
P
    ;;
    *) cp -p "$f" "/tmp/save/tree/$f" ;;
  esac || exit 1
done < /tmp/save/all
[ "$(cut -d' ' -f1 $K/last 2>/dev/null)" = a.tar ] && to=b.tar || to=a.tar
tar -cf /tmp/save/new.tar -C /tmp/save/tree moon || exit 1
seal=$(sha256sum < /tmp/save/new.tar | cut -d' ' -f1)
cat /tmp/save/new.tar > $K/$to && [ "$(sha256sum < $K/$to | cut -d' ' -f1)" = "$seal" ] || { echo "the save did not arrive whole"; exit 1; }
echo "$to $seal" > $K/last
echo "$sum" > /tmp/saved
echo "$(date -u +%FT%TZ) kept $(wc -l < /tmp/save/all) files, $(stat -c %s /tmp/save/new.tar) bytes, in $to"
rm -rf /tmp/save
