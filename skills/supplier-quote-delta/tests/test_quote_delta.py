"""Behavioral tests for the offline quote-delta CLI. Run with unittest discover."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1]
CLI = SKILL / "scripts" / "quote_delta.py"
COMMON = ("supplier_id", "item_id", "quote_period", "currency", "unit_price", "price_unit",
          "delivery_terms", "delivery_location", "tax_basis", "price_basis", "source_ref")
BASE = {
    "supplier_id": "DEMO", "item_id": "PART", "quote_period": "2025-01", "currency": "USD",
    "unit_price": "2", "price_unit": "kg", "delivery_terms": "FCA", "delivery_location": "Depot A",
    "tax_basis": "exclusive", "price_basis": "all-in", "source_ref": "Demo A!A3:L3",
    "baseline_volume": "1250", "volume_unit": "kg",
}
CURRENT = {key: BASE[key] for key in COMMON}
CURRENT.update(quote_period="2025-02", unit_price="2300", price_unit="mt", source_ref="Demo B!A2:J2")


class QuoteDeltaTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.baseline = Path(folder.name) / "baseline.csv"
        self.current = Path(folder.name) / "current.csv"

    def write(self, baseline, current):
        with self.baseline.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=COMMON + ("baseline_volume", "volume_unit"))
            writer.writeheader()
            writer.writerows(baseline)
        with self.current.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=COMMON)
            writer.writeheader()
            writer.writerows(current)

    def call(self, *args, baseline=None, current=None, current_period="2025-02"):
        return subprocess.run([
            sys.executable, str(CLI), str(baseline or self.baseline), str(current or self.current),
            "--baseline-period", "2025-01", "--current-period", current_period, *args,
        ], check=False, capture_output=True, text=True, encoding="utf-8")

    def report(self, *args, exit_code=0, **kwargs):
        result = self.call(*args, **kwargs)
        self.assertEqual(result.returncode, exit_code, result.stderr)
        self.assertEqual(result.stderr, "")
        return json.loads(result.stdout)

    def test_mixed_fixture_uses_only_matched_rows(self):
        report = self.report(
            baseline=SKILL / "assets" / "baseline.csv", current=SKILL / "assets" / "current.csv")
        self.assertEqual(report["input_rows"], {"baseline": 8, "current": 9})
        self.assertEqual(report["matched_pairs"], 3)
        self.assertEqual(report["review_records"], 6)
        self.assertEqual(report["currency_totals"], {
            "EUR": {"matched_pairs": 1, "price_only_impact": "-50"},
            "USD": {"matched_pairs": 2, "price_only_impact": "25"},
        })
        self.assertEqual(report["review_reason_counts"], {
            "currency_mismatch": 1, "duplicate_current": 1, "missing_baseline": 1,
            "missing_current": 1, "terms_mismatch": 1, "unexpected_quote_period": 1,
        })
        by_item = {row["item_id"]: row for row in report["records"]}
        coupling = by_item["COUPLING"]
        self.assertEqual(coupling["price_only_impact"], "125")
        self.assertEqual(coupling["rows"]["baseline"][0]["source_ref"], "Old sheet row 3")
        self.assertEqual([ref["line"] for ref in by_item["SPACER"]["rows"]["current"]], [6, 7])
        self.assertNotIn("price_only_impact", by_item["FERRULE"])

    def test_mixed_units_on_both_sides(self):
        self.write([BASE], [CURRENT])
        report = self.report("--strict")
        item = report["records"][0]
        self.assertEqual(
            (item["baseline_unit_price"], item["current_unit_price"], item["baseline_volume"],
             item["unit_price_delta"], item["price_only_impact"]),
            ("2000", "2300", "1.25", "300", "375"),
        )

    def test_no_currency_conversion_or_combined_total(self):
        self.write([BASE], [dict(CURRENT, currency="EUR")])
        report = self.report("--strict", exit_code=1)
        self.assertEqual(report["currency_totals"], {})
        self.assertEqual(report["review_reason_counts"], {"currency_mismatch": 1})

    def test_different_and_unconfirmed_commercial_terms_are_excluded(self):
        self.write([BASE], [dict(CURRENT, tax_basis="tbd", price_basis="base only")])
        item = self.report("--strict", exit_code=1)["records"][0]
        self.assertEqual([(i["code"], i["field"]) for i in item["issues"]],
                         [("missing_explicit_field", "tax_basis"), ("terms_mismatch", "price_basis")])

    def test_unknown_volume_and_ambiguous_ton_are_not_coerced(self):
        self.write([dict(BASE, baseline_volume="", volume_unit="ton")],
                   [dict(CURRENT, price_unit="pound")])
        report = self.report()
        self.assertEqual(report["matched_pairs"], 0)
        self.assertEqual(report["review_reason_counts"], {
            "invalid_baseline_volume": 1, "unsupported_price_unit": 1, "unsupported_volume_unit": 1,
        })

    def test_zero_volume_does_not_erase_unit_delta(self):
        self.write([dict(BASE, baseline_volume="0")], [CURRENT])
        row = self.report("--strict")["records"][0]
        self.assertEqual(row["unit_price_delta"], "300")
        self.assertEqual(row["price_only_impact"], "0")

    def test_decimal_is_exact_on_large_price_and_tiny_volume(self):
        self.write([dict(BASE, unit_price="123456789012345678901234567888", price_unit="mt",
                         baseline_volume="0.000000000001")],
                   [dict(CURRENT, unit_price="123456789012345678901234567890")])
        row = self.report("--strict")["records"][0]
        self.assertEqual(row["unit_price_delta"], "2")
        self.assertEqual(row["price_only_impact"], "0.000000000000002")

    def test_duplicates_on_both_sides_do_not_pick_a_winner(self):
        self.write([BASE, dict(BASE, unit_price="3")],
                   [CURRENT, dict(CURRENT, unit_price="2400")])
        report = self.report("--strict", exit_code=1)
        self.assertEqual(report["matched_pairs"], 0)
        self.assertEqual(report["review_reason_counts"], {"duplicate_baseline": 1, "duplicate_current": 1})

    def test_missing_identity_never_compared(self):
        self.write([dict(BASE, item_id="?")], [dict(CURRENT, item_id="?")])
        report = self.report()
        self.assertEqual(report["review_records"], 2)
        self.assertEqual(report["review_reason_counts"], {"missing_explicit_field": 2})
        self.assertTrue(all(row["item_id"] is None for row in report["records"]))

    def test_additional_quote_period_is_flagged(self):
        self.write([BASE], [dict(CURRENT, quote_period="2025-03")])
        row = self.report()["records"][0]
        self.assertEqual(row["issues"][0]["expected"], "2025-02")
        self.assertEqual(row["issues"][0]["observed"], "2025-03")

    def test_same_period_revision_is_allowed_from_distinct_files(self):
        self.write([BASE], [dict(CURRENT, quote_period="2025-01")])
        report = self.report("--strict", current_period="2025-01")
        self.assertEqual(report["matched_pairs"], 1)
        same_file = self.call(current=self.baseline, current_period="2025-01")
        self.assertEqual(same_file.returncode, 2)
        self.assertEqual(same_file.stdout, "")

    def test_line_references_include_blank_lines_and_multiline_fields(self):
        self.write([dict(BASE, source_ref="項目 3\n括號附註"), dict(BASE, item_id="OTHER")], [CURRENT])
        baseline = self.baseline.read_text(encoding="utf-8-sig")
        self.baseline.write_text(baseline.replace("source_ref,baseline_volume,volume_unit\n",
                                                  "source_ref,baseline_volume,volume_unit\n\n"),
                                 encoding="utf-8-sig")
        rows = {row["item_id"]: row for row in self.report()["records"]}
        self.assertEqual(rows["OTHER"]["rows"]["baseline"][0]["line"], 5)
        ref = rows["PART"]["rows"]["baseline"][0]
        self.assertEqual((ref["line"], ref["end_line"], ref["source_ref"]), (3, 4, "項目 3\n括號附註"))

    def test_rejects_unbounded_or_formatted_values(self):
        for bad in ("-1", "1,000", "1e3", "NaN", "Inf", "1000000000000000000000000000000",
                    "0.0000000000001", "=99+1"):
            with self.subTest(bad=bad):
                self.write([BASE], [dict(CURRENT, unit_price=bad)])
                report = self.report()
                self.assertEqual(report["review_reason_counts"], {"invalid_unit_price": 1})

    def test_blank_inputs_are_not_strict_pass(self):
        self.write([], [])
        report = self.report("--strict", exit_code=1)
        self.assertEqual(report["review_records"], 0)
        self.assertEqual(report["input_warnings"], ["empty_baseline", "empty_current"])

    def test_malformed_input_returns_no_partial_json(self):
        self.write([BASE], [CURRENT])
        with self.current.open("a", encoding="utf-8") as stream:
            stream.write("SHORT,BROKEN\n")
        result = self.call()
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("current.csv:3: expected 11 columns, got 2", result.stderr)

    def test_missing_required_column_returns_clear_error(self):
        self.write([BASE], [CURRENT])
        row = self.current.read_text(encoding="utf-8").replace("currency,", "money,", 1)
        self.current.write_text(row, encoding="utf-8")
        result = self.call()
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("missing columns: currency", result.stderr)

    def test_with_altered_current_volume_field_it_stays_price_only(self):
        self.write([BASE], [CURRENT])
        rows = self.current.read_text().splitlines()
        self.current.write_text(rows[0] + ",current_volume\n" + rows[1] + ",500000\n")
        report = self.report("--strict")
        self.assertEqual(report["currency_totals"]["USD"]["price_only_impact"], "375")


if __name__ == "__main__":
    unittest.main()

