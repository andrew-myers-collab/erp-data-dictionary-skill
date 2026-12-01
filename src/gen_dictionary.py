"""Write a dictionary skeleton (tables.md, codes.md, joins.md) from a SQLite file.

Meanings are written as TODO. A person must fill them in. The drift linter
reports each TODO as a warning. Code sections list the values found in the
data for columns that end in STS, TYP or UOM. Joins come from declared
foreign keys, or are inferred from column names. Check each inferred join.

Usage: py -3 src/gen_dictionary.py DB OUT_DIR [--force]
"""
import argparse
import sys
from pathlib import Path

import schema_util as su


def build(db):
    schema = su.read_schema(db)
    tables = ["# Tables and columns\n\nGenerated skeleton. Replace every TODO.\n"]
    codes = ["# Status and type codes\n\nEach section is TABLE.COLUMN. Generated skeleton. "
             "Replace every TODO.\n"]
    for t, cols in schema.items():
        tables.append(f"\n## {t}\n\nTODO: what one row means.\n\n"
                      "| Column | Type | Meaning |\n|---|---|---|")
        pre = su.table_prefix(cols)
        for c in cols:
            tables.append(f"| {c['name']} | {c['type']} | TODO |")
            if su.is_code_column(c["name"], pre):
                codes.append(f"\n## {t}.{c['name']}\n\n| Code | Meaning |\n|---|---|")
                for (v,) in db.execute(f'SELECT DISTINCT "{c["name"]}" FROM "{t}" ORDER BY 1'):
                    codes.append(f"| {v} | TODO |")
    joins = ["# Joins\n\nGenerated. Check each row. Cardinality is a guess.\n",
             "| From | To | Condition | Cardinality |", "|---|---|---|---|"]
    for child, parent, cc, pc, _src in su.infer_joins(db, schema):
        if len(cc) == 1:
            joins.append(f"| {child} | {parent} | {cc[0]} = {pc[0]} | many to one |")
        else:
            joins.append(f"| {child} | {parent} | {su.join_text(cc, pc)} (inferred) | many:1 |")
    return {"tables.md": "\n".join(tables) + "\n", "codes.md": "\n".join(codes) + "\n",
            "joins.md": "\n".join(joins) + "\n"}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("db")
    ap.add_argument("out_dir")
    ap.add_argument("--force", action="store_true", help="overwrite existing files")
    a = ap.parse_args(argv)
    try:
        files = build(su.connect_ro(a.db))
    except Exception as e:
        print(f"gen_dictionary: {e}", file=sys.stderr)
        return 2
    out = Path(a.out_dir)
    clash = [n for n in files if (out / n).exists()]
    if clash and not a.force:
        print(f"gen_dictionary: refusing to overwrite {', '.join(clash)} (use --force)",
              file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (out / name).write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {out / name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
