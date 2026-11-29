"""Run a distilled invoice skill on a local PDF directory with Ollama or MLX."""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True, type=Path, help="PDF directory; originals are copied")
    ap.add_argument("--out", required=True, type=Path, help="new isolated workspace; must not exist")
    ap.add_argument("--profile", required=True, type=Path)
    ap.add_argument("--skill", required=True, type=Path, help="distilled skill folder")
    ap.add_argument("--period", required=True, help="YYYY-MM")
    ap.add_argument("--run-date", help="ISO date; defaults to today in Europe/Bratislava")
    ap.add_argument("--model", default="qwen3.5:9b")
    ap.add_argument("--backend", choices=["ollama", "mlx"], default="ollama")
    ap.add_argument("--bank-requests", type=Path)
    ap.add_argument("--zip", action="store_true")
    args = ap.parse_args()
    import datetime as dt
    from zoneinfo import ZoneInfo
    dt.date.fromisoformat(args.period + "-01")
    profile = json.loads(args.profile.read_text())
    for key in ("buyer_name", "label", "layout"):
        if key not in profile:
            ap.error(f"profile needs {key}")
    files = sorted(p for p in args.input.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")
    if not files or len(files) > 100:
        ap.error("input must contain 1..100 PDFs; split larger jobs into bounded batches")
    if args.out.exists():
        ap.error("--out exists; choose a fresh workspace")
    if not (args.skill / "SKILL.md").is_file():
        ap.error("--skill must contain SKILL.md")
    args.out.mkdir(parents=True)
    docs_dir = args.out / "documents"
    docs_dir.mkdir()
    shutil.copytree(args.skill, args.out / ".skill" / "local-invoices")
    docs = []
    for n, source in enumerate(files, 1):
        shutil.copyfile(source, docs_dir / source.name)
        docs.append({"id": f"doc-{n}", "file": "documents/" + source.name, "source": "local_pdf"})
    spec = {"buyer": profile["buyer_name"], "profile": profile, "period": args.period,
            "run_date": args.run_date or dt.datetime.now(ZoneInfo("Europe/Bratislava")).date().isoformat(),
            "layout": profile["layout"], "zip": args.zip, "documents": docs,
            "mode": "reconciliation" if args.bank_requests else "period",
            "bank_requests": json.loads(args.bank_requests.read_text()) if args.bank_requests else []}
    (args.out / "input.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2))
    prompt = args.out / "prompt.md"
    prompt.write_text(f'Rendezd a {spec["buyer"]} {args.period} időszakához megadott bejövő számlákat '
                      'a mellékelt skill szerint. Ellenőrizd a PDF-eket, készíts manifestet, '
                      'devizánkénti összesítést, és sorold fel a bizonytalan iratokat. '
                      'Ha banki kérések vannak, csak azokhoz egyeztess, minden kérést őrizz meg. '
                      'Ne küldj levelet. Csak a megadott részhalmazt látod.')
    rc = subprocess.run([sys.executable, str(Path(__file__).with_name("agent.py")),
                         "--workspace", str(args.out), "--prompt", str(prompt),
                         "--model", args.model, "--backend", args.backend]).returncode
    raise SystemExit(rc)


if __name__ == "__main__":
    main()
