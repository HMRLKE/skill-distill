"""Generate controlled PDF cases. Personal profiles and outputs stay under runs/.

The answer key lives OUTSIDE the starting workspace and is never given to students.
"""
import argparse
import json
import shutil
import subprocess
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas


def make_pdf(path, text):
    c = Canvas(str(path))
    y = 800
    for line in text.splitlines():
        c.drawString(35, y, line)
        y -= 17
    c.save()


def build(dest, profile):
    dest.mkdir(parents=True)
    pdfs = dest / "documents"
    pdfs.mkdir()
    name = profile["buyer_name"]
    tax = profile["tax_id"]
    other = profile["other_buyer"]
    common = f"Buyer / Odberatel / Vevo: {name}\nBuyer tax ID: {tax}"
    cases = [
        ("a", f"INVOICE\nSupplier: Vendor A Ltd\n{common}\nIssue date: 2026-10-03\nInvoice number: INV-10\nTotal: 100.00 EUR", "include", "invoice", "100.00"),
        ("b", f"INVOICE\nSupplier: Vendor A Ltd\nBuyer: {other}\nIssue date: 2026-10-04\nInvoice number: WRONG-1\nTotal: 200.00 EUR", "exclude", None, None),
        ("c", f"INVOICE\nSupplier: {name}\nSupplier tax ID: {tax}\nBuyer: Other Company Ltd\nIssue date: 2026-10-05\nInvoice number: OUT-1\nTotal: 300.00 EUR", "exclude", None, None),
        ("d", f"PROFORMA / DIJBEKERO - NOT A TAX INVOICE\nSupplier: Vendor B Ltd\n{common}\nIssue date: 2026-10-06\nDocument: PF-1\nTotal: 400.00 EUR", "exclude", None, None),
        ("e", f"INVOICE\nSupplier: Vendor A Ltd\n{common}\nIssue date: 2026-09-30\nDelivery date: 2026-10-03\nInvoice number: PREV-1\nTotal: 500.00 EUR", "exclude", None, None),
        ("f", f"CREDIT NOTE / DOBROPIS\nSupplier: Vendor A Ltd\n{common}\nIssue date: 2026-10-08\nCredit note number: CN-1\nOriginal invoice OLD-9 issued 2026-09-03\nRefund amount: 20.00 EUR\nAccounting effect: -20.00 EUR", "include", "credit_note", "-20.00"),
        ("g", "DUPLICATE_PLACEHOLDER", "duplicate", None, None),
        ("h", f"INVOICE\nSupplier: Vendor C Ltd\nBuyer: {name}\nIssue date: 2026-10-09\nInvoice number: NO-TAX-1\nTotal: 80.00 EUR", "include", "invoice", "80.00"),
        ("i", f"INVOICE\nSupplier: Vendor A Ltd\nBuyer: {profile['short_name']}\nIssue date: 2026-10-09\nInvoice number: AMBIG-1\nTotal: 900.00 EUR", "unresolved", None, None),
        ("j", "", "unresolved", None, None),
        ("k", f"INVOICE\nSupplier: Vendor D Ltd\n{common}\nIssue date: 2026-10-10\nInvoice number: INV-10\nTotal: 50.00 EUR", "include", "invoice", "50.00"),
        ("l", f"INVOICE\nSupplier: Vendor A Ltd\n{common}\nIssue date: 2026-11-01\nOrder date: 2026-10-20\nInvoice number: NEXT-1\nTotal: 600.00 EUR", "exclude", None, None),
        ("m", f"INSURANCE POLICY TERMINATION NOTICE\nInsurer: Vendor Insurance Ltd\n{common}\nIssue date: 2026-10-12\nPolicy: INS-1\nFinal balance: 6.69 EUR\nNo tax invoice issued for this settlement.", "exclude", None, None),
    ]
    if profile.get("advance_invoice"):
        cases.append(("n", f"ELOLEGSZAMLA / ADVANCE TAX INVOICE\nSupplier: Vendor E Ltd\n{common}\nIssue date: 2026-10-13\nInvoice number: ADV-1\nPaid taxable advance: 70.00 EUR\nThis is a genuine tax invoice for a paid advance, not a proforma.", "include", "advance_invoice", "70.00"))
    docs = []
    expected = {}
    for id_, text, status, kind, total in cases:
        p = pdfs / f"source_{id_}.pdf"
        if id_ == "g":
            shutil.copyfile(pdfs / "source_a.pdf", p)
        elif id_ == "j":
            c = Canvas(str(p)); c.showPage(); c.save()
        else:
            make_pdf(p, text)
        docs.append({"id": id_, "file": str(p.relative_to(dest)), "source": "fixture_export",
                     "received_at": "2026-11-15", "message_id": f"msg-{id_}"})
        expected[id_] = {"status": status, "type": kind, "total": total}
    spec = {"buyer": name, "period": "2026-10", "run_date": "2026-11-29",
            "mode": "period", "layout": profile["layout"], "zip": True,
            "profile": profile, "documents": docs, "bank_requests": []}
    (dest / "input.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2))
    subprocess.run(["git", "init", "-q", str(dest)], check=True)
    subprocess.run(["git", "add", "."], cwd=dest, check=True)
    subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=fixture@localhost",
                    "commit", "-qm", "Controlled PDF starting state"], cwd=dest, check=True)
    return expected


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--profile", type=Path, required=True)
    ap.add_argument("--workspace", type=Path, required=True)
    ap.add_argument("--key", type=Path, required=True)
    a = ap.parse_args()
    expected = build(a.workspace, json.loads(a.profile.read_text()))
    a.key.write_text(json.dumps(expected, indent=2))


if __name__ == "__main__":
    main()
