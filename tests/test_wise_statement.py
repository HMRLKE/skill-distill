"""Offline regression fixtures for the Wise download archiver."""
import base64
import importlib.util
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from reportlab.pdfgen.canvas import Canvas


SPEC = importlib.util.spec_from_file_location(
    "wise_statement", Path(__file__).resolve().parents[1]
    / "skills/networkx-wise-statements/scripts/wise_statement.py",
)
wise = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wise)
MONTH = "2024-02"
DATES = "2024-02-01_2024-02-29"


def statement(currency, company="Networkx s.r.o.", last_day=29):
    buffer = BytesIO()
    canvas = Canvas(buffer)
    canvas.drawString(40, 800, f"{currency} statement")
    canvas.drawString(40, 780, f"February 1, 2024 [GMT+01:00] - February {last_day}, 2024 [GMT+01:00]")
    canvas.drawString(40, 760, company)
    canvas.save()
    return buffer.getvalue()


class WiseStatementTests(unittest.TestCase):
    def test_only_wise_monthly_link_is_returned(self):
        target = (
            "https://wise.com/balances/statements/balance-statement/"
            "schedule/00000000-0000-0000-0000-000000000000"
        )
        encoded = base64.urlsafe_b64encode(f"{target}?source=email#ignore".encode()).decode().rstrip("=")
        self.assertEqual(wise.wise_url(f"https://wise.com/app-link?uri={encoded}&tracking-id=1"), target)
        for url in (target.replace("wise.com", "wise.com.example"), target.replace("https", "http"),
                    "https://wise.com/app-link?uri=" + base64.urlsafe_b64encode(
                        target.replace("wise.com", "example.com").encode()).decode(),
                    "https://wise.com/balances/statements/balance-statement"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                wise.wise_url(url)

    def test_fresh_zip_and_idempotent_archive(self):
        with tempfile.TemporaryDirectory() as working:
            root = Path(working)
            downloads = root / "Downloads"
            downloads.mkdir()
            (downloads / f"statement_{DATES}_pdf.zip").touch()
            before = wise.candidates(downloads, MONTH)
            with self.assertRaisesRegex(ValueError, "nincs új fájl"):
                wise.fresh_download(downloads, MONTH, before, 0)
            source = downloads / f"statement_{DATES}_pdf (1).zip"
            expected = {currency: statement(currency) for currency in ("EUR", "HUF", "USD")}
            with ZipFile(source, "w") as archive:
                for currency, data in expected.items():
                    archive.writestr(f"statement_123_{currency}_{DATES}.pdf", data)
            self.assertEqual(wise.fresh_download(downloads, MONTH, before, 0), source)
            self.assertEqual(set(wise.read_download(source, MONTH)), set(expected))
            target = wise.save_statements(root / "Archive", MONTH, expected)
            self.assertEqual(wise.archived_statements(target, MONTH), set(expected))
            self.assertEqual(wise.save_statements(root / "Archive", MONTH, expected), target)
            with self.assertRaisesRegex(ValueError, "eltérő devizákat"):
                wise.save_statements(root / "Archive", MONTH, {"EUR": expected["EUR"]})

    def test_single_pdf_must_contain_company_and_complete_period(self):
        with tempfile.TemporaryDirectory() as working:
            source = Path(working) / f"statement_1234_EUR_{DATES}.pdf"
            for bad_data in (statement("EUR", company="Different Co."),
                             statement("EUR", last_day=28), statement("USD"), b"Not a PDF"):
                source.write_bytes(bad_data)
                with self.assertRaises(ValueError):
                    wise.read_download(source, MONTH)
            correct_pdf = statement("EUR")
            source.write_bytes(correct_pdf)
            self.assertEqual(set(wise.read_download(source, MONTH)), {"EUR"})

    def test_zip_member_cannot_escape_archive(self):
        with tempfile.TemporaryDirectory() as working:
            source = Path(working) / f"statement_{DATES}_pdf.zip"
            with ZipFile(source, "w") as archive:
                archive.writestr(f"../statement_123_EUR_{DATES}.pdf", statement("EUR"))
            with self.assertRaisesRegex(ValueError, "váratlan fájl"):
                wise.read_download(source, MONTH)


if __name__ == "__main__":
    unittest.main()
