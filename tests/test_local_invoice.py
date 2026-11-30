import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from local_invoice.agent import bounded, extract, materialize, parse_json, validate
from local_invoice.check import check
from local_invoice.fixtures import build, make_pdf
from local_invoice.planning import period_dates, query_plan
from local_invoice.agent import apply_bank_rules, apply_period_rules, classify
from local_invoice.evidence import decimal_value, exact_buyer_name, explicit_issue_date, explicitly_paid_gross, field_evidence


class InvoiceTests(unittest.TestCase):
    def test_reconciliation_packages_only_linked_candidates(self):
        result = {"decisions": [
            {"id": "credit", "status": "include", "total": "-20", "supplier": "Vendor", "currency": "EUR"},
            {"id": "unrelated", "status": "include"},
        ], "bank_matches": [{"bank_id": "refund", "document_id": "credit", "status": "matched"}]}
        apply_bank_rules(result, [{"id": "refund", "amount": "20", "currency": "EUR", "supplier": "Vendor"}])
        self.assertEqual(result["bank_matches"][0]["status"], "exact")
        self.assertEqual(result["decisions"][0]["bank_id"], "refund")
        self.assertEqual(result["decisions"][1]["status"], "exclude")

    def test_period_never_packages_explicit_supporting_notice(self):
        row = {"id": "proof", "status": "include", "type": "invoice", "issue_date": "2026-10-01"}
        apply_period_rules([row], [{"id": "proof", "supporting_notice": True}], "2026-10")
        self.assertEqual(row["status"], "exclude")

    def test_issue_date_preserves_pdf_column_order(self):
        pdf = "Dátum splatnosti:\nDátum vyhotovenia:\n27.10.2026\n13.10.2026"
        self.assertEqual(explicit_issue_date(pdf, field_evidence(pdf)), "2026-10-13")
        pdf = "Dátum splatnostiDodanie tovaru/službyDátum vyhotovenia\n11.10.202630.09.202601.10.2026"
        self.assertEqual(explicit_issue_date(pdf, field_evidence(pdf)), "2026-10-01")
        self.assertEqual(exact_buyer_name("Vevő\nExample Kft\nBudapest","Example Kft."), "Example Kft")
        self.assertIsNone(exact_buyer_name("Supplier: Example Kft\nBuyer: Buyer Kft","Example Kft"))
        self.assertEqual(exact_buyer_name("Kupujúci:\nExample s.r.o.", "Example s. r. o."), "Example s.r.o.")
        self.assertEqual(str(decimal_value("-69,99")), "-69.99")
        self.assertEqual(str(decimal_value("1.136.590,00")), "1136590.00")
        self.assertEqual(str(decimal_value("4,973.67")), "4973.67")
        with self.assertRaises(ValueError):
            decimal_value("about 4,973.67")
        self.assertEqual(explicitly_paid_gross("Cena celkom\nUhradené\n 12,18 EUR\n 12,18 EUR\nNa úhradu 0."),
                         {"total": "12.18", "currency": "EUR"})
        self.assertIsNone(explicitly_paid_gross("Cena celkom\nUhradené\n 12,18 EUR\n 10,18 EUR"))

    def test_batched_documents_keep_supplier_scope_and_restore_byte_duplicates(self):
        docs = [
            {"id": "a", "sha256": "1", "pages": 1},
            {"id": "b", "sha256": "2", "pages": 1},
            {"id": "a-copy", "sha256": "1", "pages": 1},
        ]
        requested = []

        def model(messages):
            batch = json.loads(messages[1]["content"].split("\n", 1)[1])["documents"]
            requested.extend(doc["id"] for doc in batch)
            return {"decisions": [
                {"id": doc["id"], "status": "include", "type": "invoice",
                 "issue_date": "2026-10-05", "document_number": "SAME",
                 "total": "12.00", "currency": "EUR",
                 "supplier": "Vendor " + doc["id"]}
                for doc in batch
            ], "summary_hu": ""}

        result = classify("skill", "task", {"mode": "period"}, docs, model, 1)
        self.assertEqual(requested, ["a", "b"])
        self.assertEqual([row["status"] for row in result["decisions"]],
                         ["include", "include", "duplicate"])
        self.assertEqual(result["decisions"][2]["duplicate_of"], "a")

    def test_gmail_calendar_boundaries_and_bank_window(self):
        self.assertEqual(tuple(map(str, period_dates("2026-Q4"))), ("2026-10-01", "2027-01-01"))
        profile = dict(label="Invoices", tax_id="EX123")
        q = query_plan(dict(profile=profile, period="2026-03", run_date="2026-04-01"))
        self.assertTrue(q[0].startswith('after:2026-02-13 before:2026-04-02 label:"Invoices"'))
        self.assertIn('"EX123"', q[1])
        q = query_plan(dict(profile=profile, mode="reconciliation", bank_requests=[
            dict(booking_date="2026-01-01", supplier="A", amount="-19.20", document_number="INV-X")]))
        self.assertIn("after:2025-11-17 before:2026-01-09", q[0])
        self.assertNotIn("has:attachment", q[0])
        self.assertIn("19,20", q[0])

    def test_read_only_source_and_pdf_archive(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "docs").mkdir()
            for name in ["Számla.PDF", "credit.pdf"]:
                make_pdf(root / "docs" / name, "Invoice original bytes")
            spec = {"mode": "reconciliation", "documents": [
                {"id": "a", "file": "docs/Számla.PDF"}, {"id": "b", "file": "docs/credit.pdf"}],
                "zip": True, "bank_requests": []}
            (root / "input.json").write_text(json.dumps(spec))
            rows = [dict(id="a", status="include", type="invoice", issue_date="2026-10-01", supplier="A",
                         document_number="1", total="10.10", currency="EUR", reason="buyer verified"),
                    dict(id="b", status="include", type="credit_note", issue_date="2026-10-02", supplier="B",
                         document_number="2", total="-2.20", currency="EUR", reason="refund verified")]
            result = dict(decisions=rows, queries=[], bank_matches=[], summary_hu="Ellenőrzött iratok.")
            docs = extract(root, spec)
            validate(result, docs, spec)
            original = (root / "docs/Számla.PDF").read_bytes()
            materialize(root, result, spec)
            key = {r["id"]: {k: r[k] for k in ("status", "type", "total")} for r in rows}
            self.assertEqual(check(root, key), [])
            self.assertEqual(json.loads((root / "result/totals.json").read_text()), {"EUR": "7.90"})
            self.assertEqual(original, (root / "docs/Számla.PDF").read_bytes())
            # A missing copied PDF must be detected, not merely a green model reply.
            (root / "result/2026-10/credit.pdf").unlink()
            self.assertTrue(check(root, key))

    def test_escape_and_invalid_decisions_fail(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            with self.assertRaises(ValueError):
                bounded(root, "../other.pdf")
            outside = root.parent / "outside.pdf"
            (root / "link.pdf").symlink_to(outside)
            with self.assertRaises(ValueError):
                bounded(root, "link.pdf")
        with self.assertRaises(ValueError):
            validate(dict(decisions=[dict(id="x", status="include", issue_date="2026-99-01", total="10", currency="EUR")]),
                     [dict(id="x", pages=1)], {})
        with self.assertRaises(ValueError):
            validate(dict(decisions=[]), [dict(id="x")], {})

    def test_model_output_is_not_silently_repaired(self):
        self.assertEqual(parse_json('```json\n{"a":1}\n```'), {"a": 1})
        with self.assertRaises(json.JSONDecodeError):
            parse_json('{"decisions":[')

    def test_tmux_run_script_handles_spaces_and_literal_env(self):
        # Exercise the generated shell, not just its spelling. The original runner
        # failed in the user's workspace path, which contains a space.
        module_path = Path(__file__).resolve().parents[1] / "skills/skill-distill/scripts/distill.py"
        spec = importlib.util.spec_from_file_location("distill_test", module_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with tempfile.TemporaryDirectory(prefix="distill space '") as d:
            root = Path(d)
            run = root / "run"
            run.mkdir(); (run / "skill").mkdir()
            (run / "skill/SKILL.md").write_text("skill")
            (run / "prompt.md").write_text("prompt")
            adapters = root / "adapters"
            adapters.mkdir()
            (adapters / "fake.sh").write_text('printf "%s" "$LITERAL" > "$WORKSPACE/literal.txt"\n')
            sentinel = root / "INJECTED"
            literal = f"literal `touch {sentinel}` $(touch {sentinel}) ' \" end"
            cfg = dict(base={"kind": "empty"}, setup="", name="test", tmux="test", model="x",
                       student_args="", env={"LITERAL": literal}, timeout_min=1, adapter="fake")
            mod.save(run, cfg)
            original_sh = mod.sh
            def fake_tmux(cmd, **kwargs):
                if isinstance(cmd, list) and cmd[0] == "tmux":
                    return subprocess.CompletedProcess(cmd, 0, "", "")
                return original_sh(cmd, **kwargs)
            from types import SimpleNamespace
            with patch.object(mod, "ADAPTERS", adapters), patch.object(mod, "sh", side_effect=fake_tmux):
                mod.cmd_trial(SimpleNamespace(run=str(run), iter=None, k=1))
            trial = run / "iters/01/t1"
            subprocess.run(["bash", str(trial / "run.sh")], check=True, capture_output=True)
            self.assertEqual((trial / "workspace/literal.txt").read_text(), literal)
            self.assertEqual((trial / "exit_code").read_text().strip(), "0")
            self.assertFalse(sentinel.exists())


if __name__ == "__main__":
    unittest.main()
