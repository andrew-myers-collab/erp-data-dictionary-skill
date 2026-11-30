"""Drift linter: compare the data dictionary with a SQLite database.

Reports tables, columns and codes that are missing (documented, not in the
database), extra (in the database, not documented) or changed (type or
column order). Exit code 0 = no drift, 1 = drift found, 2 = bad input.

Usage: py -3 src/drift_lint.py DB [--refs DIR] [--json]
"""
import argparse
import json
import sys

import schema_util as su

ERROR, WARN = "error", "warn"


def lint(db, refs=su.DEFAULT_REFS):
    """Return a list of finding dicts: kind, severity, target, detail."""
    tables, codes = su.parse_dictionary(refs)
    schema = su.read_schema(db)
    out = []

    def add(kind, target, detail, sev=ERROR):
        out.append({"kind": kind, "severity": sev, "target": target, "detail": detail})

    for t in sorted(set(tables) - set(schema)):
        add("MISSING_TABLE", t, "documented but not in the database")
    for t in sorted(set(schema) - set(tables)):
        add("EXTRA_TABLE", t, "in the database but not documented")

    for t in sorted(set(tables) & set(schema)):
        real = {c["name"]: c["type"] for c in schema[t]}
        doc = {c[0]: c[1] for c in tables[t]}
        for c in doc:
            if c not in real:
                add("MISSING_COLUMN", f"{t}.{c}", "documented but not in the table")
        for c in real:
            if c not in doc:
                add("EXTRA_COLUMN", f"{t}.{c}", f"in the table ({real[c]}) but not documented")
        for c in doc:
            if c in real and doc[c] != real[c]:
                add("CHANGED_TYPE", f"{t}.{c}", f"documented {doc[c]}, database {real[c]}")
        if set(real) == set(doc) and list(real) != list(doc):
            add("CHANGED_ORDER", t, "same columns, different order")
        for c in tables[t]:
            if len(c) < 3 or not c[2] or c[2].upper().startswith("TODO"):
                add("UNFILLED_MEANING", f"{t}.{c[0]}", "meaning is empty or TODO", WARN)

    # Code sections: documented codes against distinct values in the data.
    for key, rows in sorted(codes.items()):
        t, col = key.split(".")
        if t not in schema or col not in {c["name"] for c in schema[t]}:
            add("MISSING_CODE_SECTION_TARGET", key,
                "code section names a column that does not exist")
            continue
        actual = {str(r[0]) for r in db.execute(f'SELECT DISTINCT "{col}" FROM "{t}"')}
        for code in sorted(set(rows) - actual):
            add("MISSING_CODE", f"{key}={code}", "documented but never used in the data")
        for code in sorted(actual - set(rows)):
            add("EXTRA_CODE", f"{key}={code}", "used in the data but not documented")
    # Status-like columns with no code section at all.
    for t, cols in sorted(schema.items()):
        pre = su.table_prefix(cols)
        for c in cols:
            if su.is_code_column(c["name"], pre) and f"{t}.{c['name']}" not in codes:
                vals = sorted(str(r[0]) for r in db.execute(
                    f'SELECT DISTINCT "{c["name"]}" FROM "{t}"'))
                add("UNDOCUMENTED_CODES", f"{t}.{c['name']}",
                    "no code section; values in data: " + ", ".join(vals))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("db")
    ap.add_argument("--refs", default=str(su.DEFAULT_REFS), help="dictionary references folder")
    ap.add_argument("--json", action="store_true", help="print findings as JSON")
    a = ap.parse_args(argv)
    try:
        db = su.connect_ro(a.db)
        findings = lint(db, a.refs)
    except Exception as e:  # bad path, not a database, missing dictionary files
        print(f"drift_lint: {e}", file=sys.stderr)
        return 2
    errors = [f for f in findings if f["severity"] == ERROR]
    if a.json:
        print(json.dumps(findings, indent=2))
    else:
        print(f"Drift lint | db {a.db} | refs {a.refs}")
        for f in findings:
            print(f"  [{f['severity'].upper():<5}] {f['kind']:<26} {f['target']:<22} {f['detail']}")
        print(f"{len(errors)} error(s), {len(findings) - len(errors)} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
