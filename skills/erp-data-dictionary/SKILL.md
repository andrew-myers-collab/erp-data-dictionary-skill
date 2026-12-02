---
name: erp-data-dictionary
description: Data dictionary for the synthetic legacy ERP SQLite database (orders, order lines, items, inventory, purchase orders). Use before writing any query against tables ORDHDR, ORDDTL, ITMMST, INVBAL, POHDR, PODTL or PORCPT, or when a column or status code such as OHSTS, ODSTS, ODQBO or IBQHLD needs a meaning.
---

# ERP data dictionary

Read this before you query. Column names are cryptic on purpose. Do not guess
what a column or code means. If it is not in these files, say so and ask.

## Workflow

1. Read `references/tables.md` for the columns of every table you will touch.
2. Read `references/codes.md` for every status or type code you filter on.
3. Read `references/joins.md` before you join. Pre-aggregate the many side.
4. Read `references/traps.md`. It lists the known ways to get a wrong answer.
5. State your filters and the as-of date in the answer.
6. Reconcile before you report: row count and totals against an independent query.

## Tables

| Table | One row per | Prefix |
|---|---|---|
| ITMMST | item | IM |
| INVBAL | item and warehouse | IB |
| ORDHDR | sales order | OH |
| ORDDTL | sales order line | OD |
| POHDR | purchase order | PH |
| PODTL | purchase order line | PD |
| PORCPT | purchase order delivery | PR |

## Conventions

- Dates are integers in YYYYMMDD form. Zero means no date.
- Money is integer cents. Divide by 100 only when you print.
- Every column starts with its table prefix. The prefix tells you the table.
- The database is read-only for analysis. Never write to it.

## Task skills

- `open-backorder-report`: list open backordered order lines and reconcile the totals.
- `inventory-availability`: on hand, allocated, hold and available stock per item, with inbound purchase orders.
- `po-on-time-receipt`: on-time receipt rate per vendor from PORCPT delivery dates.
- `inventory-aging`: days since the last receipt per item, in buckets, with on hand per unit of measure.

The test suite (`tests/test_dictionary.py`) compares these files to the real schema.
Run it after any schema change.
