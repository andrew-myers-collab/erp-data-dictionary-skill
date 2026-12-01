# ERP data dictionary skill

[![ci](https://github.com/andrew-myers-collab/erp-data-dictionary-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/andrew-myers-collab/erp-data-dictionary-skill/actions/workflows/ci.yml)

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
report, the drift linter, two more task skills and the evaluation runner.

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

- `src/make_db.py`: builds the synthetic database (7 tables, fixed random seed).
- `src/schema_util.py`: shared schema reader and dictionary parser.
- `src/drift_lint.py`: drift linter CLI.
- `src/gen_dictionary.py`: dictionary skeleton generator.
- `src/make_erd.py`: Mermaid diagram generator. Output is `docs/erd.md`.
- `tests/test_round1.py`: tests for composite joins, `--allocate`, the baseline check and the meaning checks.
- `tests/golden/`: saved default backorder output, to prove the default did not change.
- `skills/erp-data-dictionary/`: the dictionary skill. `SKILL.md` plus `references/` (tables, codes, joins, traps).
- `skills/open-backorder-report/`, `skills/inventory-availability/`, `skills/po-on-time-receipt/`: task skills, each with a `scripts/` report.
- `evals/`: 15 questions with expected rows, `run_evals.py`, reference and naive answer files.
- `tests/`: `test_dictionary.py` (dictionary vs schema, backorder report), `test_features.py` (linter, generator, ERD, task skills, evals) and `test_round1.py` (see below).
- `demo.py`: one-command demo.

## Drift linter

Compares the dictionary with any SQLite file. It opens the file read-only.

```
py -3 src/drift_lint.py data/erp_demo.db [--refs DIR] [--json] [--write-baseline FILE | --baseline FILE]
```

It reports missing tables, columns and codes (documented, not in the database),
extra ones (in the database, not documented), changed types, changed column
order, status-like columns with no code section, and TODO meanings (warning).
Exit code: 0 clean, 1 drift, 2 bad input. Sample, after an extra column, a
dropped table and a new status value:

```
  [ERROR] MISSING_TABLE              PORCPT                 documented but not in the database
  [ERROR] EXTRA_COLUMN               ITMMST.IMNEW           in the table (TEXT) but not documented
  [ERROR] EXTRA_CODE                 ORDHDR.OHSTS=Z         used in the data but not documented
3 error(s), 0 warning(s)
```

Code checks compare the dictionary to the distinct values in the data. A code
that is documented but unused is an error, to match the existing tests.

Two meaning checks are warnings and never change the exit code. `WEAK_MEANING`
flags a meaning with fewer than 3 words, a meaning equal to the column name, or
`TBD`, `n/a` or `-`. `DUP_MEANING` flags two columns of one table with the same
meaning text. They are a heuristic: a long meaning can still be wrong.

A changed code meaning is not visible in a single snapshot. A baseline gives a
hint. `--write-baseline FILE` saves, for each status, type or unit code, its
share of the rows and the min and max of one date or quantity column (the first
date column, else the first quantity column, else the first integer column).
`--baseline FILE` compares later data with it. `CODE_MOVED` (warning) fires when
a share moves more than 25 points, or the range leaves the saved range. The
message says it is a hint, not proof. A missing or bad baseline file exits 2.

```
py -3 src/drift_lint.py data/erp_demo.db --write-baseline base.json
py -3 src/drift_lint.py data/erp_demo.db --baseline base.json
```

## Dictionary generator

```
py -3 src/gen_dictionary.py my.db out_dir [--force]
```

Writes `tables.md`, `codes.md` and `joins.md` in the same strict format the
tests parse. Every meaning is `TODO`. Code sections cover columns whose name
ends in STS, TYP or UOM (after the table prefix) and list the values in the
data. Joins come from declared foreign keys, or are inferred: a column name
minus its table prefix equals a single-column primary key name minus its
prefix. A table with a composite primary key also gets an inferred join when
another table holds a column for every key column (same name minus prefix, same
type). It is written `PRPON+PRLINE = PDPON+PDLINE (inferred)` with cardinality
`many:1`, and the ERD draws it as a dotted line. Partial overlap is not a join.
Check inferred joins and cardinality by hand. The generator refuses to
overwrite files without `--force`. The linter reports each TODO as a warning,
so unfinished meanings stay visible. A test generates a skeleton from the demo
database and checks that it matches the hand-written structure.

## Task skills

| Skill | Script | Checks |
|---|---|---|
| `open-backorder-report` | `backorder_report.py` | 6 (8 with `--allocate`) |
| `inventory-availability` | `availability_report.py` | 7 |
| `po-on-time-receipt` | `on_time_report.py` | 6 |

`po-on-time-receipt` needed delivery dates. The original schema had none, so
this release adds one table, `PORCPT` (one row per delivery). Existing tables
and the backorder report output did not change. Sample:

```
PO on-time receipt | as-of 20260430 | source erp_demo.db
VENDOR   LINES  ON TIME  LATE OPEN LATE  ON-TIME %
VEND01       6        1     2         3      16.7%
...
TOTAL       25        3     6        16      12.0%
```

A line is on time when the running delivery total reaches the ordered quantity
on or before the due date. It is a line rate, not a quantity rate.

`backorder_report.py --allocate` adds an `ALLOC` column. The plain `FILL` flag
compares each line alone to item stock, so two lines can both show `YES` for the
same stock. `--allocate` sorts the open lines by due date, order number and line
number, and gives each item's available stock to them in that order. A line is
`YES` when its open quantity fits what is left, `PART` when some stock is left,
else `NO`. It uses whole numbers. Two extra checks confirm no item is allocated
above its stock and the allocated total equals the sum of min(stock, demand) per
item. Without the flag the output is byte-identical to before.

```
py -3 skills/open-backorder-report/scripts/backorder_report.py data/erp_demo.db --allocate
```

## Evaluation set

`evals/questions.json` holds 15 business questions with expected result rows.
Some target known traps (quotes, closed headers with open lines, split
warehouse rows, ODQBO, PO receipt dates). An answer file maps question ids to
one SELECT each.

```
py -3 evals/run_evals.py data/erp_demo.db evals/reference_answers.json   # 15/15
py -3 evals/run_evals.py data/erp_demo.db evals/naive_answers.json       # 9/15
```

The runner opens the database read-only, rejects anything that is not one
SELECT, compares numbers by value and ignores row order unless a question is
marked ordered. A missing or failing answer scores zero. The expected rows
were computed once from the reference SQL. Q04 to Q06 and Q14 also match the
report scripts, and a test checks that.

## Entity relationship diagram

`docs/erd.md` holds a Mermaid `erDiagram` generated from the schema
(`py -3 src/make_erd.py data/erp_demo.db`). GitHub renders it. Keys come from
`PRAGMA table_info`. Relationships come from declared foreign keys or the same
name inference as the generator. A test fails if the file is out of date or
differs from the joins in `joins.md`.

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
- Every task skill uses the same pattern: pre-sum the many side, reconcile against
  a second query written a different way, give every source row one reason, stop on FAIL.

## Limits

- The schema is small and invented. A real ERP has hundreds of tables; the
  pattern scales by splitting `tables.md` per subject area.
- Dictionary tests check structure, not whether the meanings are right. A person
  must write and review the meanings.
- Allocation covers stock only. It ignores inbound purchase orders, warehouses
  and customer priority. Without `--allocate` the fill flag still compares each
  line alone to item stock.
- The as-of date defaults to a fixed value so the demo output is repeatable.
- Join inference works only for legacy names with a shared table prefix. A
  composite join needs every key column in the child table, with matching names
  and types. Declared composite foreign keys are not read as one join.
- The linter checks structure and codes. The meaning checks catch only short,
  placeholder or duplicate text. `CODE_MOVED` is a hint from shares and ranges,
  not proof that a meaning changed, and it needs a saved baseline.
- The eval questions are small and test SQL results only. They do not test
  whether a model loads the skill. Expected rows come from this repo's seeded
  data, so a Python version that changes `random` output would need new values.
- Skill loading (the name and description trigger) was not tested in a live
  Claude session. Only the frontmatter format is checked.

All data is synthetic. Names, items, customers and numbers are invented.
