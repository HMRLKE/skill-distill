"""Point the model to explicit PDF field labels, preserving the raw text."""
import re


DATE = r"\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}[./-]\d{1,2}[./-]\d{1,2}"
DATE_TABLE = re.compile(
    r"(Dátum splatnosti|Dátum dodania|Dodanie tovaru/služby|Dátum vyhotovenia|Dátum vystavenia)",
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
        if re.search(r"^(sorszám|számlaszám)\b|^Összesen:$|\bdobropis\b|^Dátum vyhotovenia:", line, re.I):
            end = index + 2 if line.rstrip().endswith(":") else index + 1
            hints.append(" ".join(lines[index:end]))
    return hints[:20]
