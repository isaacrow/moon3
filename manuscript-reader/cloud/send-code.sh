#!/bin/bash
# From the PC: puts the reader's newest code on the shared storage. Machines take it at their next start.
#   bash cloud/send-code.sh <a machine of data/runpod/ssh_config that is on>
set -e
cd "$(dirname "$0")/.."; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; mkdir -p "$T/moon"
cp -r reader app tools cloud/*.sh cloud/needs.txt "$T/moon/" 2>/dev/null || cp -r reader app tools cloud/*.sh "$T/moon/"
find "$T" -name __pycache__ -prune -exec rm -rf {} +
S=data/runpod/ssh_config
tar -cf - -C "$T" moon | ssh -F $S $1 'cat > /store/code.new && tar -tf /store/code.new > /dev/null && cat /store/code.new > /store/code.tar && rm /store/code.new && ls -la /store/code.tar'
scp -q -F $S cloud/idle.sh cloud/save.sh cloud/wake.sh $1:/store/
