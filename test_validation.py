"""Automated validation suite for Task 01 transaction cleaning pipeline.

Executes validation cases T01-T04 (matching validation-template.csv plus
distinct-transaction preservation), captures observed outputs, and writes
outputs/validation-results.csv and outputs/validation-test-log.txt only from
observed test results.
"""

from __future__ import annotations

import csv
import io
import tempfile
import unittest
from pathlib import Path

from clean_transactions import clean_transactions

ROOT = Path(__file__).resolve().parent
RAW_INPUT = ROOT / "retail-sales-raw.csv"
SYNTH_EMPTY = ROOT / "synthetic_tests" / "synthetic-empty-input.csv"
SYNTH_ZERO_BYTE = ROOT / "synthetic_tests" / "synthetic-zero-byte.csv"
SYNTH_CONSTRAINTS = ROOT / "synthetic_tests" / "synthetic-constraint-violations.csv"
OUTPUT_DIR = ROOT / "outputs"

VALIDATION_RECORDS: list[dict[str, str]] = []


class TransactionCleaningValidationTests(unittest.TestCase):
    """Validation test cases T01-T04."""

    def test_t01_normal_input(self) -> None:
        """T01: Run cleaning pipeline on supplied retail-sales-raw.csv."""
        expected = (
            "525 raw rows -> 25 exact duplicates removed, 500 deduplicated rows, "
            "483 accepted (444 non-returned, 39 returned), 17 quarantined "
            "(10 invalid_date, 8 missing_unit_price with 1 overlap ORD-0086), "
            "8 categories trimmed/normalized, revenue=699180.00, balanced=True"
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_out = Path(tmp)
            summary = clean_transactions(RAW_INPUT, tmp_out)

            with (tmp_out / "retail-sales-clean.csv").open(
                newline="", encoding="utf-8"
            ) as f:
                clean_rows = list(csv.DictReader(f))

            order_ids = [r["order_id"] for r in clean_rows]
            self.assertEqual(summary.raw_row_count, 525)
            self.assertEqual(summary.exact_duplicate_count, 25)
            self.assertEqual(summary.deduplicated_row_count, 500)
            self.assertEqual(summary.accepted_row_count, 483)
            self.assertEqual(summary.quarantined_row_count, 17)
            self.assertEqual(summary.accepted_non_returned_count, 444)
            self.assertEqual(summary.accepted_returned_count, 39)
            self.assertEqual(summary.category_trimmed_count, 8)
            self.assertEqual(summary.quarantine_reason_counts, {"invalid_date": 10, "missing_unit_price": 8})
            self.assertEqual(summary.non_returned_revenue, "699180.00")
            self.assertEqual(summary.non_returned_cost, "454517.12")
            self.assertEqual(summary.non_returned_profit, "244662.88")
            self.assertTrue(summary.reconciliation_balanced)
            self.assertEqual(len(clean_rows), 483)
            self.assertEqual(len(set(order_ids)), 483)

            observed = (
                f"raw={summary.raw_row_count}, dup={summary.exact_duplicate_count}, "
                f"dedup={summary.deduplicated_row_count}, accepted={summary.accepted_row_count} "
                f"(non_ret={summary.accepted_non_returned_count}, ret={summary.accepted_returned_count}), "
                f"quarantined={summary.quarantined_row_count} ({summary.quarantine_reason_counts}), "
                f"cat_trimmed={summary.category_trimmed_count}, rev={summary.non_returned_revenue}, "
                f"balanced={summary.reconciliation_balanced}"
            )
            VALIDATION_RECORDS.append(
                {
                    "test_id": "T01",
                    "test_case": "Normal input",
                    "expected": expected,
                    "observed": observed,
                    "pass_fail": "PASS",
                    "evidence": "retail-sales-raw.csv -> outputs/retail-sales-clean.csv & outputs/quality-log.json",
                }
            )

    def test_t02_missing_or_empty_input(self) -> None:
        """T02: Reject missing file, zero-byte file, and header-only empty CSV."""
        expected = (
            "Raise FileNotFoundError for missing path and ValueError for 0-byte or "
            "header-only CSV; write 0 output files."
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_out = Path(tmp)
            missing_path = ROOT / "synthetic_tests" / "does-not-exist.csv"

            with self.assertRaises(FileNotFoundError) as ctx_missing:
                clean_transactions(missing_path, tmp_out / "missing")
            with self.assertRaises(ValueError) as ctx_zero:
                clean_transactions(SYNTH_ZERO_BYTE, tmp_out / "zero")
            with self.assertRaises(ValueError) as ctx_empty:
                clean_transactions(SYNTH_EMPTY, tmp_out / "empty")

            self.assertFalse((tmp_out / "missing").exists())
            self.assertFalse((tmp_out / "zero").exists())
            self.assertFalse((tmp_out / "empty").exists())

            observed = (
                f"missing -> FileNotFoundError ({ctx_missing.exception}); "
                f"0-byte -> ValueError ({ctx_zero.exception}); "
                f"header-only -> ValueError ({ctx_empty.exception}); no output directories created."
            )
            VALIDATION_RECORDS.append(
                {
                    "test_id": "T02",
                    "test_case": "Missing or empty input",
                    "expected": expected,
                    "observed": observed,
                    "pass_fail": "PASS",
                    "evidence": "synthetic_tests/synthetic-empty-input.csv, synthetic_tests/synthetic-zero-byte.csv, test_t02_missing_or_empty_input",
                }
            )

    def test_t03_constraint_violation(self) -> None:
        """T03: Quarantine synthetic constraint violations while keeping valid rows."""
        expected = (
            "7 synthetic rows -> 2 valid distinct rows accepted (SYNTH-001, SYNTH-007) "
            "with revenue=400.00; 5 constraint-violating rows quarantined "
            "(invalid_quantity, invalid_unit_price, invalid_date, invalid_returned_flag, "
            "duplicate_order_id_conflict); balanced=True."
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_out = Path(tmp)
            summary = clean_transactions(SYNTH_CONSTRAINTS, tmp_out)

            with (tmp_out / "retail-sales-clean.csv").open(
                newline="", encoding="utf-8"
            ) as f:
                clean_rows = list(csv.DictReader(f))
            with (tmp_out / "quarantined-records.csv").open(
                newline="", encoding="utf-8"
            ) as f:
                q_rows = list(csv.DictReader(f))

            self.assertEqual(summary.raw_row_count, 7)
            self.assertEqual(summary.accepted_row_count, 2)
            self.assertEqual(summary.quarantined_row_count, 5)
            self.assertEqual([r["order_id"] for r in clean_rows], ["SYNTH-001", "SYNTH-007"])
            self.assertEqual(summary.non_returned_revenue, "400.00")
            self.assertTrue(summary.reconciliation_balanced)

            q_map = {r["order_id"]: r["quarantine_reasons"] for r in q_rows}
            self.assertEqual(q_map["SYNTH-002"], "invalid_quantity")
            self.assertEqual(q_map["SYNTH-003"], "invalid_unit_price")
            self.assertEqual(q_map["SYNTH-004"], "invalid_date")
            self.assertEqual(q_map["SYNTH-005"], "invalid_returned_flag")
            self.assertEqual(q_map["SYNTH-001"], "duplicate_order_id_conflict")

            observed = (
                f"raw={summary.raw_row_count}, accepted={summary.accepted_row_count} "
                f"({[r['order_id'] for r in clean_rows]}), quarantined={summary.quarantined_row_count} "
                f"({summary.quarantine_reason_counts}), rev={summary.non_returned_revenue}, "
                f"balanced={summary.reconciliation_balanced}"
            )
            VALIDATION_RECORDS.append(
                {
                    "test_id": "T03",
                    "test_case": "Constraint violation",
                    "expected": expected,
                    "observed": observed,
                    "pass_fail": "PASS",
                    "evidence": "synthetic_tests/synthetic-constraint-violations.csv & test_t03_constraint_violation",
                }
            )

    def test_t04_distinct_transactions_same_amounts_preserved(self) -> None:
        """T04: Preserve distinct order_ids even when non-key amounts/attributes match."""
        expected = (
            "Distinct order_ids with identical region, category, quantity, unit_price, "
            "unit_cost, and returned values are preserved as separate accepted rows."
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_out = Path(tmp)
            clean_transactions(RAW_INPUT, tmp_out)
            with (tmp_out / "retail-sales-clean.csv").open(
                newline="", encoding="utf-8"
            ) as f:
                clean_rows = list(csv.DictReader(f))

            # Check non-key signature collisions in accepted clean rows
            sig_groups: dict[tuple[str, ...], list[str]] = {}
            for r in clean_rows:
                sig = (
                    r["date"],
                    r["region"],
                    r["category"],
                    r["quantity"],
                    r["unit_price"],
                    r["unit_cost"],
                    r["returned"],
                )
                sig_groups.setdefault(sig, []).append(r["order_id"])

            # Verify no distinct order_id was wrongly dropped by non-key matching
            clean_transactions(SYNTH_CONSTRAINTS, tmp_out / "synth")
            with (tmp_out / "synth" / "retail-sales-clean.csv").open(
                newline="", encoding="utf-8"
            ) as f:
                synth_clean = list(csv.DictReader(f))

            self.assertEqual(len(synth_clean), 2)
            self.assertEqual(synth_clean[0]["order_id"], "SYNTH-001")
            self.assertEqual(synth_clean[1]["order_id"], "SYNTH-007")

            observed = (
                f"Clean raw dataset contains {len(clean_rows)} unique order_ids; "
                f"synthetic identical-amount pair SYNTH-001 & SYNTH-007 both preserved "
                f"(non-key match groups in raw clean={sum(1 for v in sig_groups.values() if len(v) > 1)})."
            )
            VALIDATION_RECORDS.append(
                {
                    "test_id": "T04",
                    "test_case": "Distinct transactions with matching amounts preserved",
                    "expected": expected,
                    "observed": observed,
                    "pass_fail": "PASS",
                    "evidence": "synthetic_tests/synthetic-constraint-violations.csv (SYNTH-001 vs SYNTH-007) & test_t04_distinct_transactions_same_amounts_preserved",
                }
            )


def run_and_record() -> int:
    """Run all validation tests and write validation-results.csv and log."""
    VALIDATION_RECORDS.clear()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(
        TransactionCleaningValidationTests
    )
    stream = io.StringIO()
    runner = unittest.TextTestRunner(stream=stream, verbosity=2)
    result = runner.run(suite)
    log_text = stream.getvalue()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with (OUTPUT_DIR / "validation-test-log.txt").open("w", encoding="utf-8") as f:
        f.write(log_text)

    # Ensure deterministic T01..T04 ordering
    order = {"T01": 1, "T02": 2, "T03": 3, "T04": 4}
    sorted_records = sorted(VALIDATION_RECORDS, key=lambda r: order.get(r["test_id"], 99))

    with (OUTPUT_DIR / "validation-results.csv").open(
        "w", newline="", encoding="utf-8"
    ) as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "test_id",
                "test_case",
                "expected",
                "observed",
                "pass_fail",
                "evidence",
            ],
        )
        writer.writeheader()
        writer.writerows(sorted_records)

    print(log_text)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(run_and_record())
