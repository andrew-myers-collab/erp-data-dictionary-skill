---
name: open-backorder-report
description: Run the open backorder report on the synthetic ERP database. Lists open sales order lines past their request date, with open quantity, value, available stock and inbound purchase orders, and reconciles row counts and totals. Use when asked for open backorders, short orders or what can be filled.
---

# Open backorder report

Load `erp-data-dictionary` first. Do not change the filters without reading its
traps list.

## Definition

A backorder line meets all of these:

1. Header: OHSTS = O and OHTYP = S.
2. Line: ODSTS is O, P or B.
3. Open quantity (ODQORD - ODQSHP - ODQCAN) is greater than zero.
4. Request date ODRDT is on or before the as-of date.

## Run

```
py -3 skills/open-backorder-report/scripts/backorder_report.py data/erp_demo.db --as-of 20260315
```

Add `--csv out.csv` to save the rows. Add `--allocate` when several lines compete
for the same stock (see Allocation). Build the database first with
`py -3 src/make_db.py`.

## Output

One row per line: order, line, item, status, request date, open quantity, open
value, available stock, inbound PO quantity, next PO due date and a fill flag
(YES, PART, NO). Then totals, a tally of every order line row by include or
exclude reason, and six reconciliation checks.

## Allocation

`--allocate` adds an `ALLOC` column after `FILL`. It orders the open lines by due
date, order number and line number, then gives each item's available stock to
them in that order. `YES` means the open quantity fits what is left. `PART` means
some stock is left but not enough. `NO` means none is left. Use `ALLOC`, not
`FILL`, to say which lines can ship. Two more checks run; stop if either shows
FAIL. Default output does not change without the flag.

## Rules

- Report the as-of date and the filters in the answer.
- If any check shows FAIL (exit code 1), do not report the figures. Find the cause first.
- The fill flag compares each line alone to item availability. Lines for the same
  item share stock, so treat YES as an upper bound. Use `--allocate` for a
  shared-stock answer.
- Do not add EA and BX quantities into one total in prose.
