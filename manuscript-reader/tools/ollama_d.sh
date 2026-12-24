#!/bin/sh
# a second Ollama whose models live on D: (C: is full). Port 11435.
export OLLAMA_MODELS="$(cd "$(dirname "$0")/.." && pwd -W)/models/ollama" OLLAMA_HOST=127.0.0.1:11435 OLLAMA_MAX_LOADED_MODELS=1
exec "$LOCALAPPDATA/Programs/Ollama/ollama.exe" serve
