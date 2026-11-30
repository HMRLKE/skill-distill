# Local invoice skills — 0.2.3

This fork adds a bounded invoice harness for Ollama and native MLX to the upstream
skill-distill teacher/student loop. It uses `init`, three frozen tmux trials,
`evidence`, `verdict`, `ledger`, `report` and the upstream user acceptance gate.
It does not fine-tune weights. A model receives one skill and extracted PDF text,
classifies the documents, and produces a JSON decision plan. Python preserves PDF
bytes, checks copies, writes manifests, sums decimal amounts and creates ZIPs.
Period runs evaluate four distinct PDFs per model call by default. The harness
deduplicates byte-identical originals before inference and groups remaining
copies only when supplier, document number, type, issue date, currency and
amount agree. The trace keeps the raw decisions.
The helper reads explicitly labeled issue dates and applies the requested
calendar bounds before packaging. It leaves conflicting date evidence for
the model and records any replacement of the model's date in decisions.json.
It also normalizes amounts such as `-69,99` and `4,973.67`. It rechecks an
excluded invoice individually when an explicit buyer block identifies the
company and the issue date can still be in scope.
When the source prints the same positive amount under total and paid, the
manifest preserves the gross amount even if the remaining balance is zero.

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

For MLX use `--backend mlx --model /path/to/mlx-checkpoint`. The period defaults
to the last complete month. Use `--period 2026-Q4` to collect a calendar quarter.
Use a new `--out` for
every run. Source files are copied and retained. Output is `result/` with the CSV,
JSON decisions, signed totals and PDF folders, plus `package.zip` if requested.
Unresolved and excluded documents remain in the manifest but outside PDF folders.
For reconciliation add `--bank-requests` pointing to a JSON array with `id`,
`booking_date`, `amount` (signed decimal string), `currency`, `supplier`, and
available references/evidence. This does not authorize sending anything.

To collect candidates with the Gmail connector, produce the queries before
running the model:

```sh
.venv/bin/python local_invoice/run.py --query-only \
  --profile runs/company-profile.json --period 2026-10
```

Use the account in the private profile, search these queries, paginate as needed
and merge by Gmail message and attachment IDs. Save original PDF attachments in
the input folder. The optional `--source-manifest` maps a saved filename to
`source`, `message_id` and `attachment_id` for the output manifest.
Profiles may specify `exclude_senders` and `broad_pdf_sweep` for the
company's complementary queries.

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
Set `LOCAL_BATCH_SIZE=4` in a trial's environment to exercise the same batching
as the normal CLI. For bank reconciliation, the model receives the
deduplicated candidate set and the bank requests together. The result includes
`bank_matches.csv` with the original signed bank amounts and matched documents.

## Scope of the evidence

Offline tests evaluate PDF interpretation, classification, grouping, duplicates,
amounts and packaging. The Python query planner supplies the Gmail queries.
Read/download through the connected Gmail actions, then pass
those original PDFs into this harness. No mail credentials, cookies, global skills,
shell-execution tools, sending, mailbox mutations or portal automation are exposed
to the student. Image-only/encrypted/unreadable PDFs remain unresolved; OCR is not
implemented here. A supplied subset cannot prove a complete monthly collection.

Private runs contain company profiles, source skills, original PDFs, teacher keys,
model replies and HTML reports. Do not commit `runs/`, `models/`, `.venv/`, tokens,
or generated local results. User acceptance is recorded only after the actual
user reviews the report; green automated checks alone do not record acceptance.
