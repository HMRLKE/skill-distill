# Local invoice skills — 0.1.0

This fork adds a bounded invoice harness for Ollama and native MLX to the upstream
skill-distill teacher/student loop. It uses `init`, three frozen tmux trials,
`evidence`, `verdict`, `ledger`, `report` and the upstream user acceptance gate.
It does not fine-tune weights. A model receives one skill and extracted PDF text,
classifies the documents, and produces a JSON decision plan. Python preserves PDF
bytes, checks copies, writes manifests, sums decimal amounts and creates ZIPs.
Model classifications are never silently corrected by the harness.

## Install

Requires Python 3.12+, Git, tmux, Ollama; native MLX requires Apple Silicon/Metal.

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements-local.txt
.venv/bin/python -m unittest discover -s tests -v
```

Use a local Ollama model already installed (`ollama list`), or download an MLX
checkpoint separately. Models, source skills, PDFs and results are ignored by Git.
MLX checkpoint names and Ollama tags are different; a tag ending in `-mlx` does not
prove that native MLX is serving it. The MLX adapter imports `mlx_lm` directly.

## Use your produced skill on local PDFs

Create a private profile JSON (keep it in `runs/`), for example:

```json
{"buyer_name":"Example Company Ltd", "tax_id":"EX123", "short_name":"Example",
 "label":"Invoices", "layout":"quarter", "mailbox":"accounts@example.invalid"}
```

`layout` is `month` or `quarter`. Use a produced skill matched to that company and
the tested backend/model. Keep the full original skill unchanged for the teacher.

```sh
.venv/bin/python local_invoice/run.py \
  --input /path/to/source-pdfs --out runs/new-job \
  --profile runs/company-profile.json --skill /path/to/produced-skill \
  --period 2026-10 --model qwen3.5:9b --backend ollama --zip
```

For MLX use `--backend mlx --model /path/to/mlx-checkpoint`. Use a NEW `--out` for
every run. Source files are copied and retained. Output is `result/` with the CSV,
JSON decisions, signed totals and PDF folders, plus `package.zip` if requested.
Unresolved and excluded documents remain in the manifest but outside PDF folders.
For reconciliation add `--bank-requests` pointing to a JSON array with `id`,
`booking_date`, `amount` (signed decimal string), `currency`, `supplier`, and
available references/evidence. This does not authorize sending anything.

## Distill and evaluate

Prepare a Git starting workspace containing `input.json` and PDFs. Store the answer
key and reference output OUTSIDE it. Adapt the upstream examples in SKILL.md:

```sh
.venv/bin/python skills/skill-distill/scripts/distill.py init runs/my-run \
  --prompt runs/prompt.md --student invoice:qwen3.5:9b \
  --base /path/to/frozen-start --reference-workspace /path/to/reference
```

Edit `skill/SKILL.md`, create independent `checks.sh`, and check the reference first.
Then use `.venv/bin/python local_invoice/suite.py trial runs/my-run` for three
trials (not three copies of the same seed). `LOCAL_BACKEND=mlx` can be stored with
`init --env`. A file lock serializes local inference to avoid GPU contention. Traces
use the extractor's Codex-exec event format for compatibility; the harness is
`invoice`, not Codex. Raw model output and backend metrics remain available.

## Scope of the evidence

Offline tests evaluate PDF interpretation, classification, grouping, duplicates,
amounts and packaging. Gmail queries in model output are a PLAN, not an executed
mailbox collection. Read/download through the connected Gmail actions, then pass
those original PDFs into this harness. No mail credentials, cookies, global skills,
shell-execution tools, sending, mailbox mutations or portal automation are exposed
to the student. Image-only/encrypted/unreadable PDFs remain unresolved; OCR is not
implemented here. A supplied subset cannot prove a complete monthly collection.

Private runs contain company profiles, source skills, original PDFs, teacher keys,
model replies and HTML reports. Do not commit `runs/`, `models/`, `.venv/`, tokens,
or generated local results. User acceptance is recorded only after the actual
user reviews the report; green automated checks alone do not record acceptance.
