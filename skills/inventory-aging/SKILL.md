---
name: inventory-aging
description: Run the inventory aging report on the synthetic ERP database. Buckets each item by days since its last purchase order receipt in PORCPT (0-30, 31-60, 61-90, 90+, or NO RECEIPT), shows on hand per unit of measure, and reconciles counts. Use when asked about stale stock, slow items or how long ago an item was last received.
---

# Inventory aging

Load `erp-data-dictionary` first. Read traps 6, 10, 12 and 14 before you change anything.

## Definition

- One row per item in ITMMST.
- Last receipt = the latest PORCPT.PRDATE on or before the as-of date for any line of that item.
- PORCPT has no item column. Join it to PODTL on PRPON = PDPON and PRLINE = PDLINE.
- Days = as-of date minus last receipt date, in calendar days.
- Buckets: 0-30, 31-60, 61-90, 90+ (91 days or more). An item with no receipt goes to NO RECEIPT.
- Each item gets exactly one bucket. The bucket is the reason for the row.
- On hand = IBQOH summed over all warehouses, per item, before the join.

## Run

```
py -3 skills/inventory-aging/scripts/aging_report.py data/erp_demo.db --as-of 20260430
```

Add `--csv out.csv` to save one row per item. The default as-of date is fixed so
the output is repeatable. Exit code: 0 reconciled, 1 a check failed, 2 bad input.

## Output

One row per item, a summary per bucket (items and on hand per unit of measure),
and six reconciliation checks. The bucket counts are checked with a second query
that does the day maths in SQL.

## Rules

- Report the as-of date and the bucket edges in the answer.
- If any check shows FAIL (exit code 1), do not report the figures. Find the cause first.
- Show on hand per unit of measure. Do not add EA and BX.
- The age is time since the last receipt, not the age of the stock on hand. Stock can
  arrive by other routes that this database does not record.
- NO RECEIPT means no delivery row on or before the as-of date. It does not mean no stock.
