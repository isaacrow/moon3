#!/bin/bash
# Starts the manuscript reader on a rented Linux machine. Everything it fetches stays beside this folder,
# so the second start is quick.        bash start.sh
set -e
cd "$(dirname "$(readlink -f "$0")")"
HERE=$PWD; KEEP=$(dirname "$HERE")/moon-programs; mkdir -p "$KEEP" runs tmp
export READER_OWN_FOLDER=1 PYTHONNOUSERSITE=1 OLLAMA_MODELS="$KEEP/models"
export PATH="$KEEP/ollama/bin:$PATH"

if [ ! -f "$KEEP/python/ready" ]; then
  echo "First time: fetching what the reader needs. About 10 to 20 minutes."
  python3 -m venv --system-site-packages "$KEEP/python" || { apt-get update -qq && apt-get install -y -qq python3-venv && python3 -m venv --system-site-packages "$KEEP/python"; }
  "$KEEP/python/bin/pip" install -q -r needs.txt
  touch "$KEEP/python/ready"
fi
if [ -z "$NO_CHAT" ]; then
  if ! command -v ollama >/dev/null; then
    echo "Fetching Ollama, which runs the chat..."
    mkdir -p "$KEEP/ollama"
    command -v zstd >/dev/null || { apt-get update -qq; apt-get install -y -qq zstd; }
    curl -fL https://ollama.com/download/ollama-linux-amd64.tar.zst | tar --zstd -x -C "$KEEP/ollama"
  fi
  if ! curl -s -o /dev/null http://127.0.0.1:11434/; then
    nohup ollama serve > runs/ollama.log 2>&1 &
    for i in $(seq 40); do curl -s -o /dev/null http://127.0.0.1:11434/ && break; sleep 1; done
  fi
  ollama list | grep -q "^qwen2.5:7b" || ollama pull qwen2.5:7b
fi

export READER_PORT=${READER_PORT:-8790}
DOOR=$((READER_PORT + 1))
export READER_CLOUD=${READER_CLOUD:-https://$RUNPOD_POD_ID-$DOOR.proxy.runpod.net}
if ! curl -s -o /dev/null http://127.0.0.1:$READER_PORT/; then
  nohup "$KEEP/python/bin/python" -X utf8 -u -m reader.server > runs/app.log 2>&1 &
  for i in $(seq 300); do curl -s -o /dev/null http://127.0.0.1:$READER_PORT/ && break; sleep 1; done
fi
curl -s -o /dev/null http://127.0.0.1:$READER_PORT/ || { echo "It did not start. The reason:"; tail -20 runs/app.log; exit 1; }
echo; echo "Ready. Your private link. Whoever has it can use the reader:"; echo
echo "$READER_CLOUD/k/$(cat data/cloud.key)"; echo
echo "It stops by itself after an hour without use, if boot.sh started it. Otherwise stop it on the RunPod page."
