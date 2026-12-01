"""Run the Wise Playwright sequence and file checked PDFs by accounting quarter."""

import argparse
import calendar
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import BadZipFile

from pypdf.errors import PdfReadError

from wise_statement import (
    DOWNLOADS, archived_statements, candidates, fresh_download, period, previous_month,
    read_download, save_statements, wise_url,
)


BROWSER = Path(__file__).resolve().parents[1] / "browser"


def month_root(year_dir, month):
    start, _ = period(month)
    if year_dir.name != str(start.year) or not year_dir.is_dir():
        raise ValueError(f"--year-dir must be an existing {start.year} directory")
    folder = year_dir / f"Q{(start.month - 1) // 3 + 1}_bankok"
    wise = folder / "Wise"
    if folder.is_symlink() or wise.is_symlink():
        raise ValueError("Quarter and Wise directories must be regular directories")
    return wise


def months_for(values):
    months = values or [previous_month()]
    for month in months:
        period(month)
    if len(months) != len(set(months)):
        raise ValueError("Requested months must be unique")
    return months


def status(root, month):
    target = root / month
    if not target.exists() and not target.is_symlink():
        return None
    return {"month": month, "directory": str(target),
            "currencies": sorted(archived_statements(target, month))}


def verified_source(folder, month):
    verified = []
    for name in sorted(candidates(folder, month)):
        path = folder / name
        try:
            verified.append((path, read_download(path, month)))
        except (ValueError, RuntimeError, BadZipFile, PdfReadError):
            continue
    if not verified:
        raise ValueError(f"No verified Wise download for {month}")
    preferred, statements = verified[0]
    if any(other != statements for _, other in verified[1:]):
        raise ValueError(f"Different verified downloads for {month}; give an explicit --file")
    return preferred


def job(month, directory):
    start, _ = period(month)
    return {"month": month, "label": f"{calendar.month_name[start.month]} {start.year}",
            "directory": str(directory / month)}


def run_jobs(mode, roots, months, *, sources=None, url=None, transport=None, downloads=DOWNLOADS):
    complete = {month: status(roots[month], month) for month in months}
    pending = [month for month in months if complete[month] is None]
    if not pending:
        return list(complete.values()), []
    with tempfile.TemporaryDirectory(prefix="networkx-wise-") as temp:
        staging = Path(temp)
        jobs = [job(month, staging) for month in pending]
        config = {"mode": mode, "jobs": jobs}
        before = {}
        if mode == "live":
            config.update(url=url, transport=transport)
            if downloads.is_dir():
                before = {month: candidates(downloads, month) for month in pending}
        else:
            entries = []
            for month in months:
                path = verified_source(sources, month)
                entries.append({"label": job(month, staging)["label"],
                                "filename": path.name, "file": str(path)})
            config["entries"] = entries
        config_file = staging / "job.json"
        config_file.write_text(json.dumps(config), encoding="utf-8")
        ran = subprocess.run(["node", str(BROWSER / "run.cjs"), str(config_file)],
                             capture_output=True, text=True, check=False)
        errors = []
        if ran.returncode:
            code = ran.stderr.strip()
            errors.append(code if re.fullmatch(r"[A-Z_]+", code) else "PLAYWRIGHT_RUN_FAILED")
        for month in pending:
            directory = staging / month
            source = None
            try:
                if directory.is_dir() and candidates(directory, month):
                    source = verified_source(directory, month)
                elif "WISE_DOWNLOAD_INCOMPLETE" in errors and month in before:
                    try:
                        source = fresh_download(downloads, month, before[month], 2)
                    except ValueError:
                        pass
                if source is None:
                    errors.append(f"{month}: MISSING_DOWNLOAD")
                    continue
                save_statements(roots[month], month, read_download(source, month))
                complete[month] = status(roots[month], month)
            except ValueError:
                errors.append(f"{month}: INVALID_OR_CONFLICTING_STATEMENT")
        if errors == ["WISE_DOWNLOAD_INCOMPLETE"] and all(complete.values()):
            errors.clear()
        return [result for result in complete.values() if result is not None], errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year-dir", type=Path, required=True)
    parser.add_argument("--month", action="append", help="YYYY-MM; repeat for multiple months")
    subs = parser.add_subparsers(dest="action", required=True)
    subs.add_parser("status")
    archive = subs.add_parser("import")
    archive.add_argument("--file", type=Path, required=True)
    replay = subs.add_parser("replay")
    replay.add_argument("--sources", type=Path, required=True)
    live = subs.add_parser("live")
    live.add_argument("--link-file", type=Path, help="Defaults to stdin")
    live.add_argument("--downloads", type=Path, default=DOWNLOADS)
    live.add_argument("--transport", choices=["extension", "cdp"], default="extension")
    args = parser.parse_args()
    try:
        months = months_for(args.month)
        roots = {month: month_root(args.year_dir.absolute(), month) for month in months}
        errors = []
        if args.action == "status":
            results = []
            for month in months:
                result = status(roots[month], month)
                if result is None:
                    errors.append(f"{month}: NOT_ARCHIVED")
                    continue
                results.append(result)
        elif args.action == "import":
            if len(months) != 1:
                raise ValueError("Import accepts one month and one package")
            month = months[0]
            save_statements(roots[month], month, read_download(args.file, month))
            results = [status(roots[month], month)]
        elif args.action == "live":
            url = None
            if any(status(roots[month], month) is None for month in months):
                url = wise_url((args.link_file.read_text() if args.link_file
                                else sys.stdin.read()).strip())
            results, errors = run_jobs("live", roots, months, url=url, transport=args.transport,
                                       downloads=args.downloads)
        else:
            results, errors = run_jobs("replay", roots, months, sources=args.sources.absolute())
    except (OSError, ValueError, RuntimeError, BadZipFile, PdfReadError) as error:
        print(json.dumps({"verified": [], "errors": [str(error)]}, ensure_ascii=False))
        return 2
    print(json.dumps({"verified": results, "errors": errors}, ensure_ascii=False))
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
