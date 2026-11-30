# ERP data dictionary skill

AI models guess when they query a legacy ERP with names like `ODQBO` and
status codes like `H`. They join across warehouses, count quotes as orders and
report wrong totals. This repo shows a fix: a data dictionary packaged as a
Claude skill (`SKILL.md` plus reference files), a task skill that uses it, and
tests that fail when the dictionary and the real schema drift apart.

## Quick start

Needs Python 3.9 or later. No packages.

```
py -3 demo.py                                  # Windows
python3 demo.py                                # macOS or Linux
py -3 -m unittest discover -s tests            # run the tests
```

The demo builds a synthetic SQLite database, then runs the open backorder
report and its reconciliation checks.

## Sample output

```
Open backorder report | as-of 20260315 | source erp_demo.db
ORDER     LN ITEM      ST DUE        OPEN      VALUE  AVAIL  INBND NEXT PO   FILL
SO000012   3 DEMO-1023 B  20260112     50   5,373.50    140      0 -         YES
SO000007   2 DEMO-1018 O  20260119      5     257.35     50    100 20260322  YES
SO000034   2 DEMO-1016 O  20260122     24   2,376.72      0     50 20260419  NO
...
Totals: 53 lines, open qty 1809, open value 111,290.69

Reconciliation:
  [PASS] row count vs independent count: 53 vs 53
  [PASS] open value total (cents): 11129069 vs 11129069
  [PASS] every ORDDTL row accounted for: 192 vs 192
```

## Layout

- `src/make_db.py`: builds the synthetic database (6 tables, fixed random seed).
- `skills/erp-data-dictionary/`: the dictionary skill. `SKILL.md` plus `references/` (tables, codes, joins, traps).
- `skills/open-backorder-report/`: task skill and its script `scripts/backorder_report.py`.
- `tests/test_dictionary.py`: compares the dictionary to `PRAGMA table_info` and the data.
- `demo.py`: one-command demo.

## Design notes

- The dictionary is plain markdown with one table per ERP table. The format is
  strict so tests can parse it. Columns, types and every status code in the data
  must match. A new column or code with no documentation fails the build.
- Traps are tested too. Each claim in `traps.md` that can be checked (quotes
  with status O, closed orders with open lines, a stale backorder column) is
  asserted against the data.
- The report pre-sums inventory and purchase orders per item before joining, so
  rows cannot multiply. It reconciles against a second query with no joins, checks
  for duplicate lines, and gives every order line row exactly one include or
  exclude reason. Money stays in integer cents.
- The skill tells the model to stop and not report figures when a check fails.

## Limits

- The schema is small and invented. A real ERP has hundreds of tables; the
  pattern scales by splitting `tables.md` per subject area.
- Dictionary tests check structure, not whether the meanings are right. A person
  must write and review the meanings.
- The fill flag compares each line alone to item stock. It does not allocate
  stock across lines.
- The as-of date defaults to a fixed value so the demo output is repeatable.
- Skill loading (the name and description trigger) was not tested in a live
  Claude session. Only the frontmatter format is checked.

All data is synthetic. Names, items, customers and numbers are invented.
