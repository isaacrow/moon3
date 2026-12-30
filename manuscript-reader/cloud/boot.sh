#!/bin/bash
# The machine's start command runs this, so the reader is there by itself whenever the machine is started:
#   bash -c "bash /workspace/moon/boot.sh & exec /start.sh"
cd "$(dirname "$(readlink -f "$0")")"
mkdir -p runs
pgrep -f "idle[.]sh" > /dev/null || nohup bash idle.sh >> runs/idle.log 2>&1 &      # first: a reader that fails to start must not cost money all night
n=${RUNPOD_CPU_COUNT:-6}; [ "$n" -gt 6 ] && n=6                  # the machine shows all its processors and lends only a few
export OMP_NUM_THREADS=$n MKL_NUM_THREADS=$n OPENBLAS_NUM_THREADS=$n NUMBA_NUM_THREADS=$n
export READER_CHAT_KEEP=3h                                       # this card has room for the chat model beside the page reader
bash start.sh > runs/boot.log 2>&1
curl -s -m 300 -o /dev/null http://127.0.0.1:11434/api/generate -d '{"model": "qwen2.5:7b", "keep_alive": "3h"}'      # so that the first question does not wait for it
