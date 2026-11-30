"""Point the model to explicit PDF field labels, preserving the raw text."""
import re
import datetime as dt
from decimal import Decimal


DATE = r"\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}[./-]\d{1,2}[./-]\d{1,2}"
DATE_TABLE = re.compile(
    r"(Dátum splatnosti|Dátum dodania|Dodanie tovaru/služby|Dátum vyhotovenia|"
    r"Dátum vystavenia|Daňová povinnosť)",
    re.I,
)
BUYER_LABEL = re.compile(r"^(?:buyer(?: / [^:]+)?|vevő|bill to|odberateľ|kupujúci|"
                         r"[zž][aá]kazn[ií]k(?: poštová adresa)?|customer)"
                         r"[ \t]*(?::[ \t]*(.*))?$", re.I)


def field_evidence(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    hints = []
    for index, line in enumerate(lines):
        columns = DATE_TABLE.findall(line)
        if len(columns) > 1:
            for nearby in lines[index + 1:index + 8]:
                dates = re.findall(DATE, nearby)
                if len(dates) == len(columns):
                    hints.append("; ".join(f"{label}: {date}" for label, date in zip(columns, dates)))
                    break
        if BUYER_LABEL.fullmatch(line):
            hints.append("Explicit buyer block: " + " | ".join(lines[index:index + 4]))
        if re.fullmatch(r"Dátum (?:vyhotovenia|vystavenia):", line, re.I):
            # Some PDFs extract the consecutive date values below separate labels.
            labels = []
            for previous in reversed(lines[max(0, index - 5):index + 1]):
                if not DATE_TABLE.fullmatch(previous.rstrip(":")):
                    break
                labels.insert(0, previous.rstrip(":"))
            dates = lines[index + 1:index + 1 + len(labels)]
            if len(labels) > 1 and len(dates) == len(labels) and all(re.fullmatch(DATE, date) for date in dates):
                hints.append("; ".join(f"{label}: {date}" for label, date in zip(labels, dates)))
                continue
        if re.search(r"^(sorszám|számlaszám)\b|^Összesen:$|\bdobropis\b|^Dátum vyhotovenia:", line, re.I):
            end = index + 2 if line.rstrip().endswith(":") else index + 1
            hints.append(" ".join(lines[index:end]))
    return hints[:20]


def explicit_issue_date(text, hints):
    labels = r"issue date|invoice date|számla kelte|kiállítás dátuma|dátum vyhotovenia|dátum vystavenia"
    date_values = set()
    for line in [*text.splitlines(), *hints]:
        match = re.search(rf"(?:{labels})\s*:?\s*({DATE})", line, re.I)
        if match:
            parts = re.split(r"[./-]", match.group(1))
            if len(parts[0]) != 4 and len(parts[-1]) != 4:
                continue
            if len(parts[0]) != 4:
                parts.reverse()
            try:
                date_values.add(dt.date(*map(int, parts)))
            except ValueError:
                continue
    if len(date_values) == 1:
        return date_values.pop().isoformat()


def exact_buyer_name(text, buyer, tax_id=""):
    def normalize(name):
        return re.sub(r"[^\w]", "", name.casefold())

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for i, line in enumerate(lines):
        match = BUYER_LABEL.fullmatch(line)
        if not match:
            continue
        after = lines[i + 1:i + 5]
        first = (match[1] or "").strip()
        if first:
            candidates = [first, *after] if re.match(r"IČO|DIČ|IČ DPH", first, re.I) else [first]
        else:
            while after and DATE_TABLE.search(after[0]):
                after.pop(0)
            candidates = after[:3]
        for candidate in candidates:
            if normalize(buyer) and normalize(candidate) == normalize(buyer):
                return candidate
            if tax_id and re.search(r"\b" + re.escape(tax_id) + r"\b", candidate, re.I) and re.match(r"IČ|DIČ|VAT", candidate, re.I):
                return buyer


def decimal_value(value):
    text = str(value).strip().replace("−", "-")
    # Preserve a currency-independent decimal. Only interpret well-formed
    # localized text and refuse ambiguous one-separator thousands formats.
    if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", text):
        return Decimal(text)
    text = re.sub(r"(?<=\d)[ \u00a0\u202f](?=\d{3}(?:\D|$))", "", text)
    if re.fullmatch(r"[+-]?\d+(?:,\d{1,2})?", text):
        return Decimal(text.replace(",", "."))
    for grouping, point in [(".", ","), (",", ".")]:
        group, decimal = re.escape(grouping), re.escape(point)
        if re.fullmatch(rf"[+-]?\d{{1,3}}(?:{group}\d{{3}})+{decimal}\d{{1,2}}", text):
            return Decimal(text.replace(grouping, "").replace(point, "."))
    raise ValueError("invalid decimal amount")


def explicitly_paid_gross(text):
    """Read a two-column gross/paid table when both amounts are printed identically."""
    pattern = (r"(?im)^Cena celkom[ \t]*\nUhradené[ \t]*\n"
               r"[ \t]*([0-9., \u00a0]+)[ \t]+([A-Z]{3})[ \t]*\n"
               r"[ \t]*([0-9., \u00a0]+)[ \t]+\2[ \t]*$")
    match = re.search(pattern, text)
    if not match:
        return
    try:
        gross = decimal_value(match[1])
        if gross > 0 and gross == decimal_value(match[3]):
            return {"total": str(gross), "currency": match[2]}
    except ValueError:
        return
