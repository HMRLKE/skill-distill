"""Validate and archive a Networkx Wise monthly statement download."""

import argparse
import calendar
import fcntl
import json
import re
import sys
import tempfile
import time
from base64 import b64decode
from datetime import date, datetime, timedelta
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zipfile import BadZipFile, ZipFile
from zoneinfo import ZoneInfo

from pypdf import PdfReader
from pypdf.errors import PdfReadError


COMPANY = "Networkx s.r.o."
TIMEZONE = ZoneInfo("Europe/Bratislava")
ARCHIVE = Path.home() / "Documents" / "Networkx" / "Wise-kivonatok"
DOWNLOADS = Path.home() / "Downloads"
SCHEDULE_PATH = re.compile(
    r"/balances/statements/balance-statement/schedule/"
    r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}"
)
MAX_BYTES = 64 * 1024 * 1024
MAX_PDFS = 40


def previous_month():
    today = datetime.now(TIMEZONE).date()
    return (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")


def period(month):
    if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month):
        raise ValueError("A hónap formátuma ÉÉÉÉ-HH.")
    start = date.fromisoformat(f"{month}-01")
    end = start.replace(day=calendar.monthrange(start.year, start.month)[1])
    return start, end


def wise_url(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc != "wise.com":
        raise ValueError("A hivatkozásnak a https://wise.com oldalra kell mutatnia.")
    if parsed.path == "/app-link":
        values = parse_qs(parsed.query).get("uri", [])
        if len(values) != 1 or not re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", values[0]):
            raise ValueError("A Wise-értesítő hivatkozása hibás.")
        encoded = values[0]
        dest = b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True)
        parsed = urlsplit(dest.decode("utf-8"))
    if (parsed.scheme != "https" or parsed.netloc != "wise.com"
            or not SCHEDULE_PATH.fullmatch(parsed.path)):
        raise ValueError("A Wise havi kivonat ütemezésének hivatkozása szükséges.")
    return "https://wise.com" + parsed.path


def filename_patterns(month):
    start, end = period(month)
    dates = f"{start}_{end}"
    return (
        re.compile(rf"statement_{dates}_pdf(?: \([0-9]+\))?\.zip", re.I),
        re.compile(rf"statement_[0-9]+_([A-Z]{{3}})_{dates}(?: \([0-9]+\))?\.pdf", re.I),
    )


def candidates(downloads, month):
    patterns = filename_patterns(month)
    files = {}
    for path in downloads.iterdir():
        if path.is_symlink() or not path.is_file():
            continue
        if any(pattern.fullmatch(path.name) for pattern in patterns):
            info = path.stat()
            files[path.name] = [info.st_ino, info.st_size, info.st_mtime_ns]
    return files


def fresh_download(downloads, month, before, timeout):
    deadline = time.monotonic() + timeout
    while True:
        new = [name for name, fingerprint in candidates(downloads, month).items()
               if fingerprint != before.get(name)]
        if len(new) > 1:
            raise ValueError("Több új, azonos időszakú letöltés található.")
        if new:
            return downloads / new[0]
        if time.monotonic() >= deadline:
            raise ValueError("A Chrome letöltései között nincs új fájl a kért időszakra.")
        time.sleep(0.5)


def verify_pdf(data, currency, month):
    if not data.startswith(b"%PDF-"):
        raise ValueError("A letöltött fájl PDF-fejléce hibás.")
    pdf = PdfReader(BytesIO(data), strict=True)
    if pdf.is_encrypted or not pdf.pages:
        raise ValueError("A letöltött PDF szövege nem ellenőrizhető.")
    lines = [" ".join(line.split()) for line in (pdf.pages[0].extract_text() or "").splitlines()]
    header = lines[:20]
    start, end = period(month)
    date_pattern = (
        rf"{calendar.month_name[start.month]} 1, {start.year} \[GMT[+-]\d{{2}}:\d{{2}}\] "
        rf"[-–] {calendar.month_name[end.month]} {end.day}, {end.year} \[GMT[+-]\d{{2}}:\d{{2}}\]"
    )
    if (COMPANY not in header or f"{currency} statement" not in header
            or not any(re.fullmatch(date_pattern, line) for line in header)):
        raise ValueError("A PDF fejlécében nem egyezik a cég, a deviza vagy a teljes hónap.")


def read_download(source, month):
    zip_pattern, pdf_pattern = filename_patterns(month)
    if source.is_symlink() or not source.is_file() or source.stat().st_size > MAX_BYTES:
        raise ValueError("A Wise-letöltés egy helyi, legfeljebb 64 MiB-os fájl lehet.")
    if zip_pattern.fullmatch(source.name):
        with ZipFile(source) as archive:
            members = archive.infolist()
            if (not 1 <= len(members) <= MAX_PDFS
                    or sum(member.file_size for member in members) > MAX_BYTES):
                raise ValueError("A Wise ZIP tartalma túl nagy vagy üres.")
            statements = {}
            for member in members:
                match = pdf_pattern.fullmatch(member.filename)
                if not match or member.flag_bits & 1:
                    raise ValueError("A Wise ZIP-ben váratlan fájl szerepel.")
                currency = match.group(1).upper()
                if currency in statements:
                    raise ValueError("Egy devizához több PDF tartozik.")
                statements[currency] = archive.read(member)
    else:
        match = pdf_pattern.fullmatch(source.name)
        if not match:
            raise ValueError("A letöltött fájl neve nem egyezik a kivonat időszakával.")
        statements = {match.group(1).upper(): source.read_bytes()}
    for currency, data in statements.items():
        verify_pdf(data, currency, month)
    return statements


def archived_statements(target, month):
    if target.is_symlink() or not target.is_dir():
        raise ValueError("A havi archívum útvonala foglalt.")
    currencies = set()
    for path in target.iterdir():
        match = re.fullmatch(rf"Wise_([A-Z]{{3}})_{month}\.pdf", path.name)
        if not match or path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
            raise ValueError("A havi archívum váratlan fájlt tartalmaz.")
        currency = match.group(1)
        data = path.read_bytes()
        verify_pdf(data, currency, month)
        currencies.add(currency)
    if not currencies:
        raise ValueError("A havi archívum üres.")
    return currencies


def save_statements(root, month, statements):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = root / month
    with (root / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if target.exists() or target.is_symlink():
            if archived_statements(target, month) != statements.keys():
                raise ValueError("A havi archívum eltérő devizákat tartalmaz.")
            return target
        with tempfile.TemporaryDirectory(prefix=f".{month}-", dir=root) as staging:
            directory = Path(staging) / month
            directory.mkdir(mode=0o700)
            for currency, data in sorted(statements.items()):
                path = directory / f"Wise_{currency}_{month}.pdf"
                path.write_bytes(data)
                path.chmod(0o600)
            directory.rename(target)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--month", default=previous_month())
    parser.add_argument("--archive-root", type=Path, default=ARCHIVE)
    parser.add_argument("--downloads", type=Path, default=DOWNLOADS)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("period")
    commands.add_parser("status")
    commands.add_parser("link", help="Read the verified Wise email button URL from stdin.")
    snapshot = commands.add_parser("snapshot")
    snapshot.add_argument("state", type=Path)
    collect = commands.add_parser("collect")
    source = collect.add_mutually_exclusive_group(required=True)
    source.add_argument("--snapshot", type=Path)
    source.add_argument("--file", type=Path)
    collect.add_argument("--timeout", type=int, default=45)
    args = parser.parse_args()
    try:
        start, _ = period(args.month)
        target = args.archive_root / args.month
        match args.command:
            case "period":
                print(f"{args.month}\t{calendar.month_name[start.month]} {start.year}")
            case "status":
                if not target.exists() and not target.is_symlink():
                    print("Hiányzik az időszak.")
                    return 1
                saved = archived_statements(target, args.month)
                print(f"{target} ({', '.join(sorted(saved))})")
            case "link":
                print(wise_url(sys.stdin.read().strip()))
            case "snapshot":
                args.state.write_text(json.dumps(candidates(args.downloads, args.month)), encoding="utf-8")
            case "collect":
                path = args.file
                if args.snapshot:
                    before = json.loads(args.snapshot.read_text(encoding="utf-8"))
                    path = fresh_download(args.downloads, args.month, before, args.timeout)
                statements = read_download(path, args.month)
                print(f"{save_statements(args.archive_root, args.month, statements)}"
                      f" ({', '.join(sorted(statements))})")
    except (OSError, ValueError, PdfReadError, BadZipFile, RuntimeError) as error:
        print(f"Wise kivonat: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
