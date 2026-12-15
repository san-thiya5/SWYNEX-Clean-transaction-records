# Task 01: Clean Transaction Records — Retail Profitability (Simulated)

> **Notice:** This project uses **simulated, synthetic practice data** (`retail-sales-raw.csv` and `synthetic_tests/*`) for the Swynex Data Analyst Internship Task 01. No real customer records, credentials, or production systems are used.

---

## 1. Deliverables & File Inventory

| Role | File | Description |
|---|---|---|
| Supplied raw input (unchanged) | [`retail-sales-raw.csv`](retail-sales-raw.csv) | Original 525-row, 8-column simulated retail transactions CSV |
| Supplied schema dictionary | [`data-dictionary.csv`](data-dictionary.csv) | Field definitions and synthetic example values |
| Supplied validation template | [`validation-template.csv`](validation-template.csv) | Blank validation template defining `T01`–`T03` |
| Cleaning & reconciliation script | [`clean_transactions.py`](clean_transactions.py) | Deterministic Python pipeline reading raw CSV and writing clean CSV + logs |
| Automated validation suite | [`test_validation.py`](test_validation.py) | Runs validation cases `T01`–`T04` and records observed evidence |
| Synthetic test fixtures | [`synthetic_tests/`](synthetic_tests/) | Clearly labeled synthetic CSVs (`synthetic-empty-input.csv`, `synthetic-zero-byte.csv`, `synthetic-constraint-violations.csv`) |
| **Clean CSV output** | [`outputs/retail-sales-clean.csv`](outputs/retail-sales-clean.csv) | 483 validated, deduplicated, normalized transaction records with `revenue`, `cost`, `profit` |
| **Quality log (CSV & JSON)** | [`outputs/quality-log.csv`](outputs/quality-log.csv), [`outputs/quality-log.json`](outputs/quality-log.json) | Row counts, anomaly tallies, category/region breakdown, revenue totals, reconciliation flag |
| Quarantined records | [`outputs/quarantined-records.csv`](outputs/quarantined-records.csv) | 17 unique records rejected for invalid dates or missing prices with `source_line` and `quarantine_reasons` |
| Removed exact duplicates | [`outputs/duplicate-records.csv`](outputs/duplicate-records.csv) | 25 exact duplicate rows removed with `source_line` |
| **Validation evidence** | [`outputs/validation-results.csv`](outputs/validation-results.csv), [`outputs/validation-test-log.txt`](outputs/validation-test-log.txt) | Recorded expected vs. observed results, pass/fail status, and test runner output |

---

## 2. Tools & Reproducibility Setup

- **Runtime:** Python `3.13.3` (uses only the Python standard library: `csv`, `datetime`, `decimal`, `json`, `pathlib`, `re`, `unittest`, `argparse` — no external packages required).
- **Commands to reproduce from the project root:**

```powershell
python clean_transactions.py
python test_validation.py
```

`retail-sales-raw.csv` is opened read-only and never modified.

---

## 3. Original-to-Output Workflow

1. **Input & Schema Guard (`clean_transactions.py`):** Verify the input CSV exists, is non-empty, contains all 8 required columns (`order_id`, `date`, `region`, `category`, `quantity`, `unit_price`, `unit_cost`, `returned`), and has at least 1 data row.
2. **Exact Duplicate Removal:** Scan rows in original file order. Keep the first occurrence of each exact 8-column record and write subsequent exact copies to `outputs/duplicate-records.csv`. Distinct `order_id` values are never deleted merely because amounts or attributes match.
3. **Label Normalization:** Trim leading/trailing whitespace and apply title-casing to `region` and `category` (fixing dirty variants such as `"home "`, `"electronics "`, `"office "`, and `"accessories "`). Preserve `order_id` as text.
4. **Strict Validation & Quarantine:**
   - Parse `date` strictly against ISO `YYYY-MM-DD` calendar dates (`datetime.date.fromisoformat`).
   - Require `unit_price` to be present and `> 0`, `unit_cost` to be present and `>= 0`, `quantity` to be a positive integer (`> 0`), `returned` to be `0` or `1`, and `order_id` to be unique across deduplicated rows.
   - Route failing records to `outputs/quarantined-records.csv` with explicit `quarantine_reasons`.
5. **Profitability Calculation (`returned = 0`):** For accepted non-returned records, compute:
   - `revenue = quantity * unit_price`
   - `cost = quantity * unit_cost`
   - `profit = revenue - cost`
   For valid returned records (`returned = 1`), retain the row in `retail-sales-clean.csv` with `revenue = 0.00`, `cost = 0.00`, `profit = 0.00` so return rates remain visible without inflating recognized sales.
6. **Reconciliation & Quality Logging:** Verify `accepted + quarantined + exact_duplicates == raw_row_count` and write `outputs/quality-log.csv` and `outputs/quality-log.json`.

---

## 4. Cleaning Results & Reconciliation Summary

| Stage / Metric | Count / Value | Notes |
|---|---:|---|
| Raw input records (`retail-sales-raw.csv`) | 525 | 8 columns, date range `2026-01-01` to `2026-05-30` |
| Exact duplicates removed | 25 | `ORD-0001` through `ORD-0025` each appeared twice identically; first copy kept |
| Deduplicated unique records | 500 | `ORD-0001` through `ORD-0500` |
| **Quarantined records** | **17** | 10 `invalid_date`, 8 `missing_unit_price` (`ORD-0086` failed both) |
| **Accepted clean records** | **483** | 444 non-returned (`returned=0`) + 39 returned (`returned=1`) |
| **Reconciliation check** | **Balanced (`True`)** | `483 + 17 + 25 = 525` |
| Category label fixes (accepted rows) | 8 | Trimmed trailing space & title-cased (`home ` ×5, `office ` ×1, `electronics ` ×1, `accessories ` ×1) |
| Non-returned gross revenue | `$699,180.00` | Sum of `quantity × unit_price` across 444 valid non-returned orders |
| Non-returned total cost | `$454,517.12` | Sum of `quantity × unit_cost` across 444 valid non-returned orders |
| Non-returned gross profit | `$244,662.88` | `revenue - cost` across 444 valid non-returned orders |

---

## 5. Key Assumptions & Decisions

1. **Exact-first deduplication before anomaly quarantine:** Removing exact duplicates first avoids double-counting anomalies (`ORD-0001` and `ORD-0018` had `invalid-date` twice in raw; `ORD-0002` and `ORD-0023` had missing `unit_price` twice in raw).
2. **Quarantine rather than impute missing `unit_price` or `invalid-date`:** Although prices in this synthetic file follow discrete tiers (`80, 120, 250, 450, 900`), guessing a missing `unit_price` from `unit_cost` or category averages would fabricate revenue; quarantining preserves auditability.
3. **Category normalization (`strip().title()`):** Trailing spaces and lowercase labels (`"home "`, `"electronics "`, `"office "`, `"accessories "`) represent formatting noise rather than distinct categories, so they are standardized to `Home`, `Electronics`, `Office`, and `Accessories`.
4. **Preserving returned orders with zero recognized revenue:** Valid orders with `returned = 1` (39 accepted rows) remain in `retail-sales-clean.csv` with `revenue = 0.00`, `cost = 0.00`, and `profit = 0.00` instead of being deleted, enabling downstream return-rate reporting while keeping profitability accurate.
5. **Exact decimal arithmetic (`Decimal`):** Monetary calculations use `decimal.Decimal` rounded to 2 decimal places (`0.01`) to avoid binary floating-point rounding drift.

---

## 6. Validation Evidence (`T01`–`T04`)

All four validation cases executed via `python test_validation.py` (`Ran 4 tests in 0.552s — OK`) and are recorded in [`outputs/validation-results.csv`](outputs/validation-results.csv) and [`outputs/validation-test-log.txt`](outputs/validation-test-log.txt):

- **`T01` — Normal input (`PASS`):** Ran `clean_transactions` on `retail-sales-raw.csv`; observed `raw=525`, `dup=25`, `dedup=500`, `accepted=483` (`444` non-returned, `39` returned), `quarantined=17` (`invalid_date: 10`, `missing_unit_price: 8`), `cat_trimmed=8`, `non_returned_revenue=699180.00`, `reconciliation_balanced=True`.
- **`T02` — Missing or empty input (`PASS`):** Tested missing path (`does-not-exist.csv` → `FileNotFoundError`), 0-byte file (`synthetic-zero-byte.csv` → `ValueError`), and header-only file (`synthetic-empty-input.csv` → `ValueError`); verified 0 output directories/files created.
- **`T03` — Constraint violation (`PASS`):** Tested `synthetic-constraint-violations.csv` (7 synthetic rows); accepted 2 valid rows (`SYNTH-001`, `SYNTH-007`; `revenue=400.00`) and quarantined 5 violating rows (`invalid_quantity`, `invalid_unit_price`, `invalid_date`, `invalid_returned_flag`, `duplicate_order_id_conflict`).
- **`T04` — Distinct transactions with matching amounts preserved (`PASS`):** Verified distinct `order_id`s (`SYNTH-001` and `SYNTH-007`) with identical non-key fields are both retained rather than collapsed.

---

## 7. Limitations

- **Unrecovered quarantined records:** The 17 quarantined rows (10 invalid dates, 8 missing prices, 1 overlap) are excluded from `retail-sales-clean.csv` and profitability totals; if source system lookups recover those fields, totals will increase.
- **Return accounting:** Setting `cost = 0.00` for `returned = 1` assumes returned inventory is fully restocked at zero net cost and incurs no return shipping or write-off fees.
- **Currency & tax:** The input dictionary specifies no currency unit or tax/discount columns; all monetary values are treated as pre-tax, single-currency units.
- **Exact-duplicate heuristic:** Deduplication relies on identical 8-column rows (`ORD-0001`–`ORD-0025`). If a downstream system ever emits conflicting records under the same `order_id`, they are quarantined (`duplicate_order_id_conflict`) for manual review rather than merged.
