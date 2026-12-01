#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
export TRIAL_SEED="${TRIAL_SEED:-$(basename "$(dirname "$WORKSPACE")" | tr -cd '0-9')}"
export HF_HUB_OFFLINE=1
skill_path=("$WORKSPACE"/.skill/*/SKILL.md)
cd "$ROOT"
exec "${LOCAL_PYTHON:-$ROOT/.venv/bin/python}" -m local_invoice.wise_agent \
  --year-dir "$WORKSPACE/2026" --sources "$WISE_REPLAY_SOURCES" --prompt "$PROMPT_FILE" \
  --student-skill "${skill_path[0]}" --model "$MODEL" --backend "${LOCAL_BACKEND:-ollama}" \
  --trace "$TRACE_DIR/session.jsonl"
