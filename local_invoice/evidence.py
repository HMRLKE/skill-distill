"""Point the model to explicit PDF field labels, preserving the raw text."""
import re
import datetime as dt


DATE = r"\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}[./-]\d{1,2}[./-]\d{1,2}"
DATE_TABLE = re.compile(
    r"(Dátum splatnosti|Dátum dodania|Dodanie tovaru/služby|Dátum vyhotovenia|"
    r"Dátum vystavenia|Daňová povinnosť)",
    re.I,
)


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
        if re.match(r"^(vevő|bill to|odberateľ|zákazník|buyer)(?:\s*:.*)?$", line, re.I):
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


def exact_buyer_name(text, buyer):
    def normalize(name):
        return re.sub(r"[^\w]", "", name.casefold())

    matcher = re.compile(r"^\s*(?:buyer(?: / [^:\n]+)?|vevő|bill to|odberateľ|zákazník)"
                         r"\s*(?::\s*)?(?P<name>[^\n]*)$", re.I | re.M)
    for match in matcher.finditer(text):
        name = match["name"].strip()
        if not name:
            following = text[match.end():].strip().splitlines()
            if following and DATE_TABLE.search(following[0]):
                following = following[1:]
            name = following[0] if following else ""
        if normalize(buyer) and normalize(name) == normalize(buyer):
            return name
