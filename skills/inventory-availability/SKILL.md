---
name: inventory-availability
description: Run the inventory availability report on the synthetic ERP database. Shows on hand, allocated, quality hold, available and inbound purchase order quantity per item, flags items with no stock record, and reconciles totals. Use when asked what stock is available, what is on hold, or which items are out of stock.
---

# Inventory availability

Load `erp-data-dictionary` first. Read traps 6, 7, 9 and 12 before you change anything.

## Definition

- Available = IBQOH - IBQAL - IBQHLD, summed over the chosen warehouses.
- One row per item in ITMMST. An item with no INVBAL row shows zero and the flag NO STOCK RECORD.
- Inbound = PDQORD - PDQRCV on lines with PHSTS = O and PDSTS = O or P.
- Stock and inbound are summed per item before the join, so rows cannot multiply.

## Run

```
py -3 skills/inventory-availability/scripts/availability_report.py data/erp_demo.db
```

Options: `--warehouse W01`, `--item-status A`, `--short-only` (zero or negative
available), `--csv out.csv`.

## Output

One row per item with on hand, allocated, hold, available, inbound and a flag.
Then totals, a count of items with no stock record, and seven reconciliation checks.

## Rules

- Report the warehouse filter and item status filter in the answer.
- If any check shows FAIL (exit code 1), do not report the figures. Find the cause first.
- Totals mix EA and BX units. Quote a total only per item or per unit of measure.
- Available stock is not free stock. Allocation is already removed, but open
  orders that are not yet allocated still compete for it.
- The data has no cost of stock on hand in this report. Do not quote stock value.
