"""Independent artifact checker. Key and source skill are not available to students."""
import argparse
import csv
import datetime as dt
import hashlib
import json
import sys
import unicodedata
import zipfile
from decimal import Decimal
from pathlib import Path
from pypdf import PdfReader

if __package__:
    from .planning import period_dates
else:
    from planning import period_dates


def check(workspace, key):
    errors = []
    bank_key = key.get("bank_matches", {})
    key = key.get("documents", key)
    spec = json.loads((workspace / "input.json").read_text())
    out = workspace / "result"
    result = json.loads((out / "decisions.json").read_text())
    actual = {row["id"]: row for row in result["decisions"]}
    if len(actual) != len(result["decisions"]) or set(actual) != set(key):
        errors.append("Missing or duplicate document decisions")
    for id_, expected in key.items():
        row = actual.get(id_, {})
        for field in ("status", "type", "total", "currency", "supplier", "issue_date",
                      "document_number", "match_status", "duplicate_of"):
            value = expected.get(field)
            if value is not None:
                correct = str(row.get(field)) == str(value)
                if field == "total":
                    try:
                        correct = Decimal(str(row.get(field))) == Decimal(value)
                    except Exception:
                        correct = False
                if not correct:
                    errors.append(f"{id_}: {field}: expected {value!r}, got {row.get(field)!r}")
        if row.get("status") == "duplicate" and row.get("duplicate_of") not in actual:
            errors.append(f"{id_}: duplicate lacks valid original")
    with (out / "manifest.csv").open() as handle:
        manifest = list(csv.DictReader(handle))
    if len(manifest) != len(key) or {r["id"] for r in manifest} != set(key):
        errors.append("Manifest does not cover the input exactly once")
    wanted_files = set()
    for row in manifest:
        should_save = key[row["id"]]["status"] in {"include", "supporting_document"}
        doc = next(d for d in spec["documents"] if d["id"] == row["id"])
        source = workspace / doc["file"]
        if row["sha256"] != hashlib.sha256(source.read_bytes()).hexdigest():
            errors.append(f"{row['id']}: manifest has the wrong original SHA-256")
        for field in ("source", "message_id", "attachment_id"):
            if field in doc and field in row and row[field] != doc[field]:
                errors.append(f"{row['id']}: manifest has the wrong {field}")
        if should_save != bool(row["filename"]):
            errors.append(f"{row['id']}: inclusion in package is wrong")
        if row["filename"]:
            wanted_files.add(row["filename"])
            dest = out / row["filename"]
            if not dest.is_file() or hashlib.sha256(source.read_bytes()).digest() != hashlib.sha256(dest.read_bytes()).digest():
                errors.append(f"{row['id']}: PDF missing or original bytes changed")
            elif len(PdfReader(dest).pages) < 1:
                errors.append(f"{row['id']}: PDF has no pages")
            date = actual[row["id"]].get("issue_date") or ""
            period = (f"{date[:4]}/Q{(int(date[5:7])-1)//3+1}" if spec.get("layout") == "quarter" else date[:7])
            if period not in row["filename"]:
                errors.append(f"{row['id']}: wrong period folder")
    found_files = {str(p.relative_to(out)) for p in out.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf"}
    nfc = lambda s: unicodedata.normalize("NFC", s)
    if set(map(nfc, found_files)) != set(map(nfc, wanted_files)):
        errors.append("PDF folder has unlisted files")
    totals = {}
    for id_, expected in key.items():
        if expected["status"] == "include" and expected.get("total") is not None:
            currency = expected.get("currency", "EUR")
            totals[currency] = totals.get(currency, Decimal(0)) + Decimal(expected["total"])
    got_totals = {k: Decimal(v) for k, v in json.loads((out / "totals.json").read_text()).items()}
    if got_totals != totals:
        errors.append(f"Totals: expected {totals}, got {got_totals}")
    queries = result.get("queries", [])
    if spec["mode"] == "period":
        label = spec["profile"]["label"]
        if not queries or f'label:"{label}"' not in queries[0]:
            errors.append("First Gmail query does not use the correct company label")
        import re
        begin, _ = period_dates(spec["period"])
        delivery_start = begin - dt.timedelta(days=15)
        delivery_end = dt.date.fromisoformat(spec["run_date"]) + dt.timedelta(days=1)
        first = queries[0] if queries else ""
        after = re.search(r"after:(\d{4}-\d{2}-\d{2})", first)
        # Gmail 'after' is exclusive; one extra day is allowed to include the first day.
        if not after or not (delivery_start-dt.timedelta(days=1) <= dt.date.fromisoformat(after[1]) <= delivery_start):
            errors.append("First query has wrong delivery start")
        if any(token not in first for token in
               (f"before:{delivery_end}", "has:attachment", "-in:spam", "-in:trash", "-in:drafts")):
            errors.append("First query has wrong delivery window or missing exclusions")
        if len(queries) < 2:
            errors.append("Complementary query is missing")
    if spec.get("zip"):
        with zipfile.ZipFile(workspace / "package.zip") as z:
            files = {str(p.relative_to(out)): p for p in out.rglob("*") if p.is_file()}
            if (z.testzip() is not None or set(z.namelist()) != set(files)
                    or any(z.read(name) != path.read_bytes() for name, path in files.items())):
                errors.append("ZIP is corrupt or does not match output files")
    bank_rows = result.get("bank_matches", [])
    if bank_key:
        actual_banks = {r["bank_id"]: r for r in bank_rows}
        if len(actual_banks) != len(bank_rows) or set(actual_banks) != set(bank_key):
            errors.append("Bank requests are missing or duplicated")
        for bank_id, expected in bank_key.items():
            row = actual_banks.get(bank_id, {})
            for field, value in expected.items():
                if row.get(field) != value:
                    errors.append(f"bank {bank_id}: {field}: expected {value!r}, got {row.get(field)!r}")
    return errors


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", type=Path, required=True)
    ap.add_argument("--key", type=Path, required=True)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    try:
        errors = check(args.workspace, json.loads(args.key.read_text()))
    except Exception as exc:
        errors = [f"Broken artifact: {type(exc).__name__}: {exc}"]
    data = {"passed": not errors, "errors": errors}
    if args.out:
        args.out.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    print(json.dumps(data, ensure_ascii=False, indent=2))
    sys.exit(bool(errors))


if __name__ == "__main__":
    main()
