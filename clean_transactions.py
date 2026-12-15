"""Clean and reconcile retail transaction records for Task 01 (simulated project).

Reads a raw transaction CSV matching data-dictionary.csv, removes exact duplicate
rows (keeping the first occurrence), normalizes text labels, enforces strict ISO
date parsing and field constraints, quarantines invalid records with reasons,
computes revenue/profitability for valid non-returned orders, and emits a clean
CSV plus structured quality and reconciliation logs.
"""

from __future__ import annotations

import argparse
import csv
import datetime
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

REQUIRED_COLUMNS = (
    "order_id",
    "date",
    "region",
    "category",
    "quantity",
    "unit_price",
    "unit_cost",
    "returned",
)

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass
class CleaningSummary:
    """Structured reconciliation and data-quality summary for a cleaning run."""

    input_file: str
    raw_row_count: int = 0
    exact_duplicate_count: int = 0
    deduplicated_row_count: int = 0
    accepted_row_count: int = 0
    quarantined_row_count: int = 0
    accepted_non_returned_count: int = 0
    accepted_returned_count: int = 0
    category_trimmed_count: int = 0
    category_case_normalized_count: int = 0
    region_normalized_count: int = 0
    quarantine_reason_counts: dict[str, int] = field(default_factory=dict)
    accepted_by_category: dict[str, int] = field(default_factory=dict)
    accepted_by_region: dict[str, int] = field(default_factory=dict)
    non_returned_revenue: str = "0.00"
    non_returned_cost: str = "0.00"
    non_returned_profit: str = "0.00"
    reconciliation_balanced: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "input_file": self.input_file,
            "raw_row_count": self.raw_row_count,
            "exact_duplicate_count": self.exact_duplicate_count,
            "deduplicated_row_count": self.deduplicated_row_count,
            "accepted_row_count": self.accepted_row_count,
            "quarantined_row_count": self.quarantined_row_count,
            "accepted_non_returned_count": self.accepted_non_returned_count,
            "accepted_returned_count": self.accepted_returned_count,
            "category_trimmed_count": self.category_trimmed_count,
            "category_case_normalized_count": self.category_case_normalized_count,
            "region_normalized_count": self.region_normalized_count,
            "quarantine_reason_counts": self.quarantine_reason_counts,
            "accepted_by_category": self.accepted_by_category,
            "accepted_by_region": self.accepted_by_region,
            "non_returned_revenue": self.non_returned_revenue,
            "non_returned_cost": self.non_returned_cost,
            "non_returned_profit": self.non_returned_profit,
            "reconciliation_balanced": self.reconciliation_balanced,
        }


def _parse_iso_date(value: str) -> str | None:
    """Strictly parse YYYY-MM-DD calendar dates; return normalized string or None."""
    cleaned = value.strip()
    if not ISO_DATE_RE.match(cleaned):
        return None
    try:
        datetime.date.fromisoformat(cleaned)
    except ValueError:
        return None
    return cleaned


def _parse_positive_int(value: str) -> int | None:
    """Parse a strictly positive integer string."""
    cleaned = value.strip()
    if not cleaned:
        return None
    try:
        parsed = int(cleaned)
    except ValueError:
        return None
    return parsed if parsed > 0 else None


def _parse_decimal(value: str, allow_zero: bool = False) -> Decimal | None:
    """Parse a finite decimal value enforcing > 0 (or >= 0 when allow_zero=True)."""
    cleaned = value.strip()
    if not cleaned:
        return None
    try:
        parsed = Decimal(cleaned)
    except InvalidOperation:
        return None
    if not parsed.is_finite():
        return None
    if allow_zero:
        return parsed if parsed >= Decimal("0") else None
    return parsed if parsed > Decimal("0") else None


def _validate_and_clean_row(
    row: dict[str, str],
    seen_order_ids: set[str],
) -> tuple[dict[str, str] | None, list[str], dict[str, bool]]:
    """Validate one deduplicated row and return (cleaned_row, reasons, norm_flags)."""
    reasons: list[str] = []
    norm_flags = {
        "category_trimmed": False,
        "category_case_normalized": False,
        "region_normalized": False,
    }

    order_id = row["order_id"].strip()
    if not order_id:
        reasons.append("missing_order_id")
    elif order_id in seen_order_ids:
        reasons.append("duplicate_order_id_conflict")

    parsed_date = _parse_iso_date(row["date"])
    if parsed_date is None:
        reasons.append("invalid_date")

    raw_region = row["region"]
    norm_region = raw_region.strip().title()
    if not norm_region:
        reasons.append("missing_region")
    elif norm_region != raw_region:
        norm_flags["region_normalized"] = True

    raw_category = row["category"]
    trimmed_category = raw_category.strip()
    norm_category = trimmed_category.title()
    if not norm_category:
        reasons.append("missing_category")
    else:
        if trimmed_category != raw_category:
            norm_flags["category_trimmed"] = True
        if norm_category != trimmed_category:
            norm_flags["category_case_normalized"] = True

    quantity = _parse_positive_int(row["quantity"])
    if quantity is None:
        reasons.append("invalid_quantity")

    raw_price = row["unit_price"].strip()
    unit_price: Decimal | None = None
    if not raw_price:
        reasons.append("missing_unit_price")
    else:
        unit_price = _parse_decimal(raw_price, allow_zero=False)
        if unit_price is None:
            reasons.append("invalid_unit_price")

    raw_cost = row["unit_cost"].strip()
    unit_cost: Decimal | None = None
    if not raw_cost:
        reasons.append("missing_unit_cost")
    else:
        unit_cost = _parse_decimal(raw_cost, allow_zero=True)
        if unit_cost is None:
            reasons.append("invalid_unit_cost")

    raw_returned = row["returned"].strip()
    if raw_returned not in {"0", "1"}:
        reasons.append("invalid_returned_flag")

    if reasons:
        return None, reasons, norm_flags

    assert parsed_date is not None
    assert quantity is not None
    assert unit_price is not None
    assert unit_cost is not None

    returned = int(raw_returned)
    if returned == 0:
        revenue = (unit_price * quantity).quantize(Decimal("0.01"))
        cost = (unit_cost * quantity).quantize(Decimal("0.01"))
        profit = (revenue - cost).quantize(Decimal("0.01"))
    else:
        revenue = Decimal("0.00")
        cost = Decimal("0.00")
        profit = Decimal("0.00")

    cleaned = {
        "order_id": order_id,
        "date": parsed_date,
        "region": norm_region,
        "category": norm_category,
        "quantity": str(quantity),
        "unit_price": f"{unit_price.quantize(Decimal('0.01'))}",
        "unit_cost": f"{unit_cost.quantize(Decimal('0.01'))}",
        "returned": str(returned),
        "revenue": f"{revenue}",
        "cost": f"{cost}",
        "profit": f"{profit}",
    }
    return cleaned, [], norm_flags


def clean_transactions(input_path: Path, output_dir: Path) -> CleaningSummary:
    """Run the full cleaning, quarantine, and reconciliation pipeline."""
    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    with input_path.open("r", newline="", encoding="utf-8") as infile:
        reader = csv.DictReader(infile)
        if reader.fieldnames is None:
            raise ValueError(f"Input file is empty (missing header): {input_path}")

        missing_cols = [c for c in REQUIRED_COLUMNS if c not in reader.fieldnames]
        if missing_cols:
            raise ValueError(f"Missing required columns {missing_cols} in {input_path}")

        raw_rows = list(reader)

    if not raw_rows:
        raise ValueError(f"Input file contains header only and 0 data rows: {input_path}")

    summary = CleaningSummary(
        input_file=str(input_path),
        raw_row_count=len(raw_rows),
    )

    seen_exact_rows: set[tuple[str, ...]] = set()
    dedup_rows: list[tuple[int, dict[str, str]]] = []
    duplicate_rows: list[dict[str, str]] = []

    for row_num, row in enumerate(raw_rows, start=2):
        exact_key = tuple(row[col] for col in REQUIRED_COLUMNS)
        if exact_key in seen_exact_rows:
            dup_record = {col: row[col] for col in REQUIRED_COLUMNS}
            dup_record["source_line"] = str(row_num)
            dup_record["reason"] = "exact_duplicate"
            duplicate_rows.append(dup_record)
        else:
            seen_exact_rows.add(exact_key)
            dedup_rows.append((row_num, row))

    summary.exact_duplicate_count = len(duplicate_rows)
    summary.deduplicated_row_count = len(dedup_rows)

    seen_order_ids: set[str] = set()
    accepted_rows: list[dict[str, str]] = []
    quarantined_rows: list[dict[str, str]] = []
    reason_counter: Counter[str] = Counter()
    category_counter: Counter[str] = Counter()
    region_counter: Counter[str] = Counter()

    total_revenue = Decimal("0.00")
    total_cost = Decimal("0.00")
    total_profit = Decimal("0.00")

    for source_line, row in dedup_rows:
        cleaned, reasons, norm_flags = _validate_and_clean_row(row, seen_order_ids)
        order_id_trimmed = row["order_id"].strip()
        if order_id_trimmed:
            seen_order_ids.add(order_id_trimmed)

        if reasons:
            for r in reasons:
                reason_counter[r] += 1
            q_record = {col: row[col] for col in REQUIRED_COLUMNS}
            q_record["source_line"] = str(source_line)
            q_record["quarantine_reasons"] = ";".join(reasons)
            quarantined_rows.append(q_record)
            continue

        assert cleaned is not None
        accepted_rows.append(cleaned)
        category_counter[cleaned["category"]] += 1
        region_counter[cleaned["region"]] += 1

        if norm_flags["category_trimmed"]:
            summary.category_trimmed_count += 1
        if norm_flags["category_case_normalized"]:
            summary.category_case_normalized_count += 1
        if norm_flags["region_normalized"]:
            summary.region_normalized_count += 1

        if cleaned["returned"] == "0":
            summary.accepted_non_returned_count += 1
            total_revenue += Decimal(cleaned["revenue"])
            total_cost += Decimal(cleaned["cost"])
            total_profit += Decimal(cleaned["profit"])
        else:
            summary.accepted_returned_count += 1

    summary.accepted_row_count = len(accepted_rows)
    summary.quarantined_row_count = len(quarantined_rows)
    summary.quarantine_reason_counts = dict(sorted(reason_counter.items()))
    summary.accepted_by_category = dict(sorted(category_counter.items()))
    summary.accepted_by_region = dict(sorted(region_counter.items()))
    summary.non_returned_revenue = f"{total_revenue:.2f}"
    summary.non_returned_cost = f"{total_cost:.2f}"
    summary.non_returned_profit = f"{total_profit:.2f}"
    summary.reconciliation_balanced = (
        summary.accepted_row_count
        + summary.quarantined_row_count
        + summary.exact_duplicate_count
        == summary.raw_row_count
    )

    output_dir.mkdir(parents=True, exist_ok=True)

    clean_fields = list(REQUIRED_COLUMNS) + ["revenue", "cost", "profit"]
    with (output_dir / "retail-sales-clean.csv").open(
        "w", newline="", encoding="utf-8"
    ) as f:
        writer = csv.DictWriter(f, fieldnames=clean_fields)
        writer.writeheader()
        writer.writerows(accepted_rows)

    quarantine_fields = list(REQUIRED_COLUMNS) + ["source_line", "quarantine_reasons"]
    with (output_dir / "quarantined-records.csv").open(
        "w", newline="", encoding="utf-8"
    ) as f:
        writer = csv.DictWriter(f, fieldnames=quarantine_fields)
        writer.writeheader()
        writer.writerows(quarantined_rows)

    dup_fields = list(REQUIRED_COLUMNS) + ["source_line", "reason"]
    with (output_dir / "duplicate-records.csv").open(
        "w", newline="", encoding="utf-8"
    ) as f:
        writer = csv.DictWriter(f, fieldnames=dup_fields)
        writer.writeheader()
        writer.writerows(duplicate_rows)

    with (output_dir / "quality-log.json").open("w", encoding="utf-8") as f:
        json.dump(summary.to_dict(), f, indent=2)

    quality_rows = [
        {"metric": "raw_row_count", "value": str(summary.raw_row_count), "notes": "Total data records in raw input"},
        {"metric": "exact_duplicate_count", "value": str(summary.exact_duplicate_count), "notes": "Exact duplicate rows removed (first copy kept)"},
        {"metric": "deduplicated_row_count", "value": str(summary.deduplicated_row_count), "notes": "Unique rows after exact duplicate removal"},
        {"metric": "accepted_row_count", "value": str(summary.accepted_row_count), "notes": "Valid clean records written to retail-sales-clean.csv"},
        {"metric": "accepted_non_returned_count", "value": str(summary.accepted_non_returned_count), "notes": "Valid records with returned=0"},
        {"metric": "accepted_returned_count", "value": str(summary.accepted_returned_count), "notes": "Valid records with returned=1 (revenue/cost/profit set to 0.00)"},
        {"metric": "quarantined_row_count", "value": str(summary.quarantined_row_count), "notes": "Unique deduplicated rows failing date, price, or constraint checks"},
        {"metric": "quarantine_invalid_date", "value": str(reason_counter.get("invalid_date", 0)), "notes": "Deduplicated rows with invalid ISO date"},
        {"metric": "quarantine_missing_unit_price", "value": str(reason_counter.get("missing_unit_price", 0)), "notes": "Deduplicated rows with missing unit_price"},
        {"metric": "category_trimmed_count", "value": str(summary.category_trimmed_count), "notes": "Accepted rows with trailing/leading whitespace trimmed in category"},
        {"metric": "category_case_normalized_count", "value": str(summary.category_case_normalized_count), "notes": "Accepted rows title-cased in category"},
        {"metric": "non_returned_revenue", "value": summary.non_returned_revenue, "notes": "Sum of quantity * unit_price for valid non-returned orders"},
        {"metric": "non_returned_cost", "value": summary.non_returned_cost, "notes": "Sum of quantity * unit_cost for valid non-returned orders"},
        {"metric": "non_returned_profit", "value": summary.non_returned_profit, "notes": "Total gross profit (revenue - cost) for valid non-returned orders"},
        {"metric": "reconciliation_balanced", "value": str(summary.reconciliation_balanced), "notes": "accepted + quarantined + duplicates == raw_row_count"},
    ]
    with (output_dir / "quality-log.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["metric", "value", "notes"])
        writer.writeheader()
        writer.writerows(quality_rows)

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Clean retail transaction records and produce quality/reconciliation logs."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("retail-sales-raw.csv"),
        help="Path to raw transaction CSV (default: retail-sales-raw.csv)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("outputs"),
        help="Directory for cleaned CSV and logs (default: outputs)",
    )
    args = parser.parse_args()
    summary = clean_transactions(args.input, args.output_dir)
    print(json.dumps(summary.to_dict(), indent=2))


if __name__ == "__main__":
    main()
