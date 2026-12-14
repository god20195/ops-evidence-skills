import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_register.py"
SOURCE = ROOT / "references" / "examples" / "source.json"
REGISTER = ROOT / "references" / "examples" / "register.json"


class RegisterTest(unittest.TestCase):
    def setUp(self):
        self.source = json.loads(SOURCE.read_text(encoding="utf-8"))
        self.register = json.loads(REGISTER.read_text(encoding="utf-8"))
        self.rows = self.register["items"]

    def cli(self, source, register, fmt="json"):
        return subprocess.run([sys.executable, str(SCRIPT), str(source), str(register), "--format", fmt],
                              capture_output=True, text=True, encoding="utf-8", check=False)

    def check(self, status, *, raw=None, fmt="json"):
        with tempfile.TemporaryDirectory() as tmp:
            source, register = (Path(tmp) / name for name in ("source.json", "register.json"))
            source.write_text(json.dumps(self.source, ensure_ascii=False), encoding="utf-8")
            register.write_text(raw if raw is not None else json.dumps(self.register, ensure_ascii=False),
                                encoding="utf-8")
            result = self.cli(source, register, fmt)
        self.assertEqual(result.returncode, status, result.stderr + result.stdout)
        self.assertEqual(result.stderr, "")
        return json.loads(result.stdout) if fmt == "json" else result.stdout

    def codes(self, status=1):
        return [issue["code"] for issue in self.check(status)["issues"]]

    def test_good_corpus_and_open_fields(self):
        r = self.check(0)
        self.assertEqual((r["result"], r["errors"], r["warnings"]), ("linkage_passed", 0, 2))
        self.assertTrue(r["manual_review_required"])
        checked = {row["id"]: row for row in r["locally_checked_rows"]}
        self.assertEqual(set(checked), {"D01", "A01", "A02", "A03", "D02"})
        self.assertEqual(checked["A01"]["line_ids"]["owner"], ["L02"])
        self.assertEqual(checked["A02"]["missing"], ["owner", "due_date"])

    def test_quote_on_wrong_line(self):
        self.rows[1]["evidence"]["owner"][0]["line_id"] = "L01"
        self.assertIn("QUOTE_MISMATCH", self.codes())

    def test_unknown_line_id(self):
        self.rows[1]["evidence"]["statement"][0]["line_id"] = "l02"
        self.assertIn("UNKNOWN_LINE", self.codes())

    def test_exact_punctuation(self):
        self.rows[0]["evidence"]["statement"][0]["quote"] = "確認採用東側入口."
        self.assertIn("QUOTE_MISMATCH", self.codes())

    def test_values_without_literal_in_field_quote(self):
        self.rows[1]["owner"], self.rows[1]["due_date"] = "引導組", "2031-04-20"
        self.assertEqual(self.codes().count("CLAIM_WITHOUT_LITERAL"), 2)

    def test_exact_value_requires_separate_field_citation(self):
        del self.rows[1]["evidence"]["owner"]
        self.assertIn("CLAIM_WITHOUT_LITERAL", self.codes())

    def test_explicit_tentative_fields_still_disallowed(self):
        row = self.rows[3]
        row["owner"], row["due_date"] = "引導組", "2031-04-20"
        row["evidence"]["owner"] = [{"line_id": "L03", "quote": "建議由引導組"}]
        row["evidence"]["due_date"] = [{"line_id": "L03", "quote": "在 2031-04-20"}]
        self.assertEqual(self.codes().count("ASSIGNMENT_NOT_ALLOWED"), 2)

    def test_unresolved_or_pure_decision_cannot_assert_owner(self):
        self.rows[0]["owner"] = self.rows[4]["owner"] = "主持"
        self.assertEqual(self.codes().count("ASSIGNMENT_NOT_ALLOWED"), 2)

    def test_invalid_date_even_if_quoted(self):
        for raw in ("2031-02-29", "下週五"):
            with self.subTest(raw=raw):
                self.setUp()
                row = self.rows[1]
                self.source["lines"][1]["text"] = self.source["lines"][1]["text"].replace(row["due_date"], raw)
                for refs in row["evidence"].values():
                    for c in refs:
                        c["quote"] = c["quote"].replace(row["due_date"], raw)
                row["due_date"] = raw
                self.assertIn("BAD_DUE_DATE", self.codes())

    def test_owner_and_deadline_independent(self):
        self.rows[1]["due_date"] = None
        del self.rows[1]["evidence"]["due_date"]
        self.assertEqual(self.check(0)["locally_checked_rows"][1]["missing"], ["due_date"])

    def test_do_not_smuggle_evidence_into_null_fields(self):
        self.rows[1]["owner"] = None
        self.assertIn("EVIDENCE_FOR_NULL", self.codes())

    def test_source_duplicates_and_stale_revision(self):
        self.source["lines"].append({"id": "L02", "text": "主持：內容仍待確認。"})
        self.register["source_id"] = "observatory-rehearsal-r0"
        self.assertTrue({"DUPLICATE_LINE_ID", "SOURCE_ID_MISMATCH"} <= set(self.codes()))

    def test_typo_and_invalid_status(self):
        self.rows[1]["due"] = self.rows[1].pop("due_date")
        self.rows[0]["status"] = "confirmed"
        self.assertTrue({"UNEXPECTED_KEY", "MISSING_KEY", "BAD_STATUS"} <= set(self.codes()))

    def test_duplicate_citation(self):
        citations = self.rows[1]["evidence"]["statement"]
        citations.append(citations[0].copy())
        self.assertIn("DUPLICATE_CITATION", self.codes())

    def test_input_errors(self):
        for raw in ("{", '{"source_id":"a","source_id":"b","items":[]}', '{"items":NaN}'):
            with self.subTest(raw=raw):
                self.assertEqual(self.check(2, raw=raw)["result"], "input_error")

    def test_empty_register_does_not_prove_completeness(self):
        self.rows.clear()
        report = self.check(0)
        self.assertEqual(report["locally_checked_rows"], [])
        self.assertTrue(report["manual_review_required"])

    def test_negative_exact_quote_can_pass_linkage_not_semantics(self):
        self.source["lines"].append({"id": "L08", "text": "主持：場佈組並沒有答應更新入口圖。"})
        evidence = self.rows[1]["evidence"]
        evidence["statement"] = [{"line_id": "L08", "quote": "場佈組並沒有答應更新入口圖。"}]
        evidence["owner"] = [{"line_id": "L08", "quote": "場佈組並沒有答應"}]
        report = self.check(0)
        self.assertTrue(report["manual_review_required"])
        self.assertIn("status", report["scope"])

    def test_hash_but_no_quote_in_report(self):
        result = self.cli(SOURCE, REGISTER)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)["source_sha256"], hashlib.sha256(SOURCE.read_bytes()).hexdigest())
        self.assertNotIn("增加觀測點先記成提案，今天沒定案。", result.stdout)

    def test_safe_markdown(self):
        self.rows[0]["summary"] = "[text](example) <label>"
        report = self.check(0, fmt="markdown")
        self.assertNotIn("[text](example)", report)
        self.assertIn("&lt;label&gt;", report)
        self.assertIn("Manual review required", report)


if __name__ == "__main__":
    unittest.main()
