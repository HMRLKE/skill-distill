"""Run a distilled invoice skill on a local PDF directory with Ollama or MLX."""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from planning import period_dates, query_plan


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=Path, help="PDF directory; originals are copied")
    ap.add_argument("--out", type=Path, help="new isolated workspace; must not exist")
    ap.add_argument("--profile", required=True, type=Path)
    ap.add_argument("--skill", type=Path, help="distilled skill folder")
    ap.add_argument("--period", help="YYYY-MM or YYYY-Q1 through YYYY-Q4; default is last complete month")
    ap.add_argument("--run-date", help="ISO date; defaults to today in Europe/Bratislava")
    ap.add_argument("--model", default="qwen3.5:9b")
    ap.add_argument("--backend", choices=["ollama", "mlx"], default="ollama")
    ap.add_argument("--bank-requests", type=Path)
    ap.add_argument("--batch-size", type=int, default=4)
    ap.add_argument("--query-only", action="store_true", help="print the Gmail queries and stop")
    ap.add_argument("--source-manifest", type=Path, help="JSON mapping PDF filenames to source metadata")
    ap.add_argument("--zip", action="store_true")
    args = ap.parse_args()
    import datetime as dt
    from zoneinfo import ZoneInfo
    run_date = dt.date.fromisoformat(args.run_date) if args.run_date else dt.datetime.now(ZoneInfo("Europe/Bratislava")).date()
    period = args.period or (run_date.replace(day=1) - dt.timedelta(days=1)).isoformat()[:7]
    period_start, period_end = period_dates(period)
    profile = json.loads(args.profile.read_text())
    for key in ("buyer_name", "label", "layout"):
        if key not in profile:
            ap.error(f"profile needs {key}")
    spec = {"buyer": profile["buyer_name"], "profile": profile, "period": period,
            "period_start": period_start.isoformat(), "period_end_exclusive": period_end.isoformat(),
            "run_date": run_date.isoformat(),
            "layout": profile["layout"], "zip": args.zip,
            "mode": "reconciliation" if args.bank_requests else "period",
            "bank_requests": json.loads(args.bank_requests.read_text()) if args.bank_requests else []}
    if args.query_only:
        print("\n".join(query_plan(spec)))
        return
    if not all((args.input, args.out, args.skill)):
        ap.error("--input, --out and --skill are required when packaging PDFs")
    files = sorted(p for p in args.input.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")
    if not files or len(files) > 100:
        ap.error("input must contain 1..100 PDFs; split larger jobs into bounded batches")
    if args.out.exists():
        ap.error("--out exists; choose a fresh workspace")
    if not (args.skill / "SKILL.md").is_file():
        ap.error("--skill must contain SKILL.md")
    sources = json.loads(args.source_manifest.read_text()) if args.source_manifest else {}
    if not isinstance(sources, dict) or not set(sources) <= {p.name for p in files}:
        ap.error("source manifest must map input PDF filenames to metadata")
    source_fields = {"source", "message_id", "attachment_id"}
    if any(not isinstance(metadata, dict) or not set(metadata) <= source_fields
           or any(not isinstance(value, str) for value in metadata.values())
           for metadata in sources.values()):
        ap.error("source manifest entries may contain only source, message_id and attachment_id strings")
    args.out.mkdir(parents=True)
    docs_dir = args.out / "documents"
    docs_dir.mkdir()
    shutil.copytree(args.skill, args.out / ".skill" / "local-invoices")
    docs = []
    for n, source in enumerate(files, 1):
        shutil.copyfile(source, docs_dir / source.name)
        docs.append({"id": f"doc-{n}", "file": "documents/" + source.name,
                     "source": "local_pdf", **sources.get(source.name, {})})
    spec["documents"] = docs
    (args.out / "input.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2))
    prompt = args.out / "prompt.md"
    prompt.write_text(f'Rendezd a {spec["buyer"]} {period} időszakához megadott bejövő számlákat '
                      'a mellékelt skill szerint. Ellenőrizd a PDF-eket, készíts manifestet, '
                      'devizánkénti összesítést, és sorold fel a bizonytalan iratokat. '
                      'Ha banki kérések vannak, csak azokhoz egyeztess, minden kérést őrizz meg. '
                      'Ne küldj levelet. Csak a megadott részhalmazt látod.')
    rc = subprocess.run([sys.executable, str(Path(__file__).with_name("agent.py")),
                         "--workspace", str(args.out), "--prompt", str(prompt),
                         "--model", args.model, "--backend", args.backend,
                         "--batch-size", str(args.batch_size)]).returncode
    raise SystemExit(rc)


if __name__ == "__main__":
    main()
