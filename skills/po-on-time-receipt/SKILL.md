---
name: po-on-time-receipt
description: Run the purchase order on-time receipt report on the synthetic ERP database. Scores each purchase order line as on time, late or open late using delivery dates in PORCPT, rolls up by vendor, and reconciles counts. Use when asked about vendor on-time delivery, late purchase orders or receipt performance.
---

# PO on-time receipt

Load `erp-data-dictionary` first. Read trap 14 before you change anything.

## Definition

A PO line is scored when all of these hold:

1. PDQORD is greater than zero.
2. PDSTS and PHSTS are not X (cancelled).
3. PDDUE is on or before the as-of date.

Outcome of a scored line:

- ON TIME: the running total of PORCPT.PRQTY (deliveries on or before the as-of
  date) reaches PDQORD on or before PDDUE.
- LATE: the total reaches PDQORD after PDDUE.
- OPEN LATE: the total never reaches PDQORD and the line is past due.

On-time % = ON TIME lines divided by scored lines. This is a line rate, not a
quantity rate. A line with a partial delivery on time and the rest late is LATE.

## Run

```
py -3 skills/po-on-time-receipt/scripts/on_time_report.py data/erp_demo.db --as-of 20260430
```

Add `--csv out.csv` to save one row per scored line.

## Output

A per-vendor table, a total row, a tally of every PODTL row by outcome, and six
reconciliation checks. The on-time count is checked with a second query that
uses correlated subqueries and no Python totals.

## Rules

- Report the as-of date and the scope rules in the answer.
- If any check shows FAIL (exit code 1), do not report the figures. Find the cause first.
- Do not use PDSTS = R as proof of on time. It has no date.
- PHVEND is a bare code (trap 13). Do not invent vendor names.
- Vendors with few lines give noisy rates. Quote the line count with each rate.
