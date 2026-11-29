#!/usr/bin/env bash
# Task-specific local invoice harness. No global skills, shell tools or mail writes.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
export TRIAL_SEED="${TRIAL_SEED:-$(basename "$(dirname "$WORKSPACE")" | tr -cd '0-9')}"
export TRIAL_SEED="${TRIAL_SEED:-42}"
exec "${LOCAL_PYTHON:-$ROOT/.venv/bin/python}" "$ROOT/local_invoice/agent.py" \
  --workspace "$WORKSPACE" --prompt "$PROMPT_FILE" --model "$MODEL" \
  --backend "${LOCAL_BACKEND:-ollama}" --batch-size "${LOCAL_BATCH_SIZE:-0}" \
  --trace "$TRACE_DIR/session.jsonl"
