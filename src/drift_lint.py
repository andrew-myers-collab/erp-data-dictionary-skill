"""Drift linter: compare the data dictionary with a SQLite database.

Reports tables, columns and codes that are missing (documented, not in the
database), extra (in the database, not documented) or changed (type or
column order). Exit code 0 = no drift, 1 = drift found, 2 = bad input.

Two warning checks need no database change. WEAK_MEANING flags a meaning with
fewer than 3 words, a meaning equal to the column name, or TBD, n/a or "-".
DUP_MEANING flags two columns of one table with the same meaning text.

A baseline file catches a code whose meaning may have shifted. It stores, per
code, the share of rows and the min and max of one date or quantity column.
CODE_MOVED (warning, a hint and not proof) fires when a share moves more than
25 points or the range leaves the old range.

Usage: py -3 src/drift_lint.py DB [--refs DIR] [--json]
                               [--write-baseline FILE | --baseline FILE]
"""
import argparse
import json
import os
import sys

import schema_util as su

ERROR, WARN = "error", "warn"
SHARE_LIMIT = 25.0  # points of row share
PLACEHOLDERS = {"tbd", "n/a", "-"}


def range_column(cols, code_col, pre):
    """Pick the column whose range tracks a code: a date, else a quantity,
    else the first integer column. Key and code columns are skipped."""
    ints = [c["name"] for c in cols
            if c["type"].upper() == "INTEGER" and not c["pk"] and c["name"] != code_col]
    for tags in (("DT", "DATE", "DUE"), ("Q",)):
        for n in ints:
            suffix = n[len(pre):]
            if any(suffix.startswith(t) or suffix.endswith(t) for t in tags):
                return n
    return ints[0] if ints else None


def make_baseline(db):
    """Return {"T.COL": {"column": C, "codes": {code: {share, min, max}}}}."""
    out = {}
    for t, cols in sorted(su.read_schema(db).items()):
        pre = su.table_prefix(cols)
        for c in cols:
            if not su.is_code_column(c["name"], pre):
                continue
            rc = range_column(cols, c["name"], pre)
            total = db.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            rng = f', MIN("{rc}"), MAX("{rc}")' if rc else ", NULL, NULL"
            codes = {}
            for v, n, lo, hi in db.execute(
                    f'SELECT "{c["name"]}", COUNT(*){rng} FROM "{t}" GROUP BY 1'):
                codes[str(v)] = {"share": round(100.0 * n / total, 4), "min": lo, "max": hi}
            out[f"{t}.{c['name']}"] = {"column": rc, "codes": codes}
    return out


def moved_findings(db, baseline):
    """Compare the data with a baseline. Return CODE_MOVED findings."""
    now, out = make_baseline(db), []
    for key, old in sorted(baseline.items()):
        cur = now.get(key, {"codes": {}})["codes"]
        for code, o in sorted(old["codes"].items()):
            n = cur.get(code)
            share = n["share"] if n else 0.0
            why = []
            if abs(share - o["share"]) > SHARE_LIMIT + 1e-9:
                why.append(f"share moved {o['share']:.1f}% to {share:.1f}%")
            if n and o["min"] is not None and n["min"] is not None \
                    and (n["min"] < o["min"] or n["max"] > o["max"]):
                why.append(f"{old['column']} range {o['min']}..{o['max']} "
                           f"became {n['min']}..{n['max']}")
            if why:
                out.append({"kind": "CODE_MOVED", "severity": WARN,
                            "target": f"{key}={code}",
                            "detail": "hint, not proof: " + "; ".join(why)})
    return out


def meaning_findings(tables):
    """WEAK_MEANING and DUP_MEANING warnings. Unfilled meanings are skipped."""
    out = []
    for t, rows in sorted(tables.items()):
        seen = {}
        for c in rows:
            m = c[2].strip() if len(c) > 2 else ""
            if not m or m.upper().startswith("TODO"):
                continue
            if len(m.split()) < 3 or m.rstrip(".").lower() == c[0].lower()                     or m.lower() in PLACEHOLDERS:
                out.append({"kind": "WEAK_MEANING", "severity": WARN, "target": f"{t}.{c[0]}",
                            "detail": f"meaning is too short or a placeholder: {m}"})
            seen.setdefault(m.lower(), []).append(c[0])
        for cols in seen.values():
            if len(cols) > 1:
                out.append({"kind": "DUP_MEANING", "severity": WARN, "target": f"{t}.{cols[1]}",
                            "detail": "same meaning text as " + ", ".join(cols[:1] + cols[2:])})
    return out


def lint(db, refs=su.DEFAULT_REFS, baseline=None):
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
    out += meaning_findings(tables)
    if baseline is not None:
        out += moved_findings(db, baseline)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("db")
    ap.add_argument("--refs", default=str(su.DEFAULT_REFS), help="dictionary references folder")
    ap.add_argument("--json", action="store_true", help="print findings as JSON")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--write-baseline", metavar="FILE", help="save code shares and ranges")
    g.add_argument("--baseline", metavar="FILE", help="compare with a saved baseline")
    a = ap.parse_args(argv)
    try:
        db = su.connect_ro(a.db)
        base = None
        if a.baseline:
            if not os.path.isfile(a.baseline):
                raise FileNotFoundError(f"baseline not found: {a.baseline}")
            with open(a.baseline, encoding="utf-8") as f:
                base = json.load(f)
        findings = lint(db, a.refs, base)
        if a.write_baseline:
            with open(a.write_baseline, "w", encoding="utf-8", newline="\n") as f:
                json.dump(make_baseline(db), f, indent=1, sort_keys=True)
                f.write("\n")
            print(f"wrote baseline {a.write_baseline}", file=sys.stderr)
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
