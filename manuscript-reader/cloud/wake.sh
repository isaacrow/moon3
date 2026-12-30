#!/bin/bash
# The start command of a freshly rented machine. The reader lives packed on Runpod's shared storage, which is good for a few
# big files and cannot hold a database that is in use; so everything is unpacked onto the machine's own disk first.
#   bash -c "bash /store/wake.sh > /root/wake.log 2>&1 & exec /start.sh"
#   /store/packed/*.tar   the reader as it was sent       /store/code.tar   its code, when newer (send-code.sh)
#        /store/kept/   what was changed online since (save.sh)
STORE=${STORE:-/store}; W=/workspace; began=$(date +%s)
mkdir -p $W/moon/runs
# First of all: a machine on which something goes wrong below must not cost money all night.
for f in idle.sh save.sh; do cp $STORE/$f $W/moon/$f; done
nohup bash $W/moon/idle.sh >> $W/moon/runs/idle.log 2>&1 &
fail=0; pids=()
for t in $STORE/packed/*.tar; do ( tar -xf "$t" -C $W --no-same-owner || { echo "BAD $t"; exit 1; } ) & pids+=($!); done
for p in "${pids[@]}"; do wait $p || fail=1; done
[ $fail = 0 ] || { echo "The files did not unpack whole. Nothing is started and nothing will be saved."; exit 1; }
echo "unpacked in $(( $(date +%s) - began )) s"
[ -f $STORE/code.tar ] && tar -xf $STORE/code.tar -C $W --no-same-owner && echo "newer code put in"
last=$(cat $STORE/kept/last 2>/dev/null)                         # "a.tar <sha256>" or "b.tar <sha256>"
if [ -n "$last" ]; then
  set -- $last
  if [ "$(sha256sum < $STORE/kept/$1 | cut -d' ' -f1)" = "$2" ]; then tar -xf $STORE/kept/$1 -C $W --no-same-owner && ( cd $W && xargs -d "\n" -r rm -f < moon/runs/gone ) && echo "put back: $1"
  else echo "BAD kept/$1: the changes made online do not fit their seal; nothing will be saved over them"; exit 1; fi
fi
touch $W/moon/runs/woke                                          # from here on, save.sh may save
bash $W/moon/boot.sh
echo "awake after $(( $(date +%s) - began )) s"
