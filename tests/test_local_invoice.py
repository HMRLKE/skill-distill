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


class InvoiceTests(unittest.TestCase):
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
