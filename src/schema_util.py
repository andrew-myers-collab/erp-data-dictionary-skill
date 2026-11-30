"""Shared helpers: read a SQLite schema and parse the dictionary markdown."""
import os
import re
import sqlite3
from pathlib import Path

DEFAULT_REFS = Path(__file__).resolve().parent.parent / "skills" / "erp-data-dictionary" / "references"
CODE_SUFFIXES = ("STS", "TYP", "UOM")  # columns that should have a code section


def connect_ro(path):
    """Open a SQLite file read-only. Fail loudly if the file is missing."""
    if not os.path.isfile(path):
        raise FileNotFoundError(f"database not found: {path}")
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    return sqlite3.connect(uri, uri=True)


def read_schema(db):
    """Return {table: [{name, type, pk}]} in column order."""
    out = {}
    names = [r[0] for r in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    for t in names:
        out[t] = [{"name": r[1], "type": r[2], "pk": r[5]}
                  for r in db.execute(f'PRAGMA table_info("{t}")')]
    return out


def table_prefix(cols):
    """Common leading text of all column names (the legacy table prefix)."""
    names = [c["name"] for c in cols]
    pre = os.path.commonprefix(names)
    return pre if len(pre) >= 2 and len(names) > 1 else ""


def find_relations(db, schema):
    """Return [(child, parent, child_col, parent_col, source)].

    Uses declared foreign keys first. If a table declares none, it infers
    links: a column whose name, minus the table prefix, equals the name of a
    single-column primary key in another table, minus that table's prefix.
    """
    rels = []
    pk1 = {}  # suffix -> (table, column, type) for single-column primary keys
    for t, cols in schema.items():
        pks = [c for c in cols if c["pk"]]
        pre = table_prefix(cols)
        if len(pks) == 1 and pre:
            pk1[pks[0]["name"][len(pre):]] = (t, pks[0]["name"], pks[0]["type"])
    for t, cols in schema.items():
        fks = db.execute(f'PRAGMA foreign_key_list("{t}")').fetchall()
        if fks:
            for fk in fks:
                rels.append((t, fk[2], fk[3], fk[4], "declared"))
            continue
        pre = table_prefix(cols)
        if not pre:
            continue
        for c in cols:
            hit = pk1.get(c["name"][len(pre):])
            if hit and hit[0] != t and hit[2] == c["type"]:
                rels.append((t, hit[0], c["name"], hit[1], "inferred"))
    return rels


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse_sections(path, header_re):
    """Return {section: [cells]} for markdown tables under matching headers."""
    out, cur = {}, None
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        m = re.match(header_re, line)
        if m:
            cur, out[m.group(1)] = m.group(1), []
        elif cur and line.startswith("|"):
            cells = _cells(line)
            if cells[0] and cells[0] not in ("Column", "Code") \
                    and not set(cells[0]) <= set("-: "):
                out[cur].append(cells)
    return out


def parse_dictionary(refs=DEFAULT_REFS):
    """Return (tables, codes). tables: {T: [(col, type, meaning)]};
    codes: {'T.COL': {code: meaning}}."""
    refs = Path(refs)
    tables = {t: [tuple(c) for c in rows] for t, rows in
              parse_sections(refs / "tables.md", r"## (\w+)$").items()}
    codes = {k: {r[0]: r[1] if len(r) > 1 else "" for r in rows} for k, rows in
             parse_sections(refs / "codes.md", r"## (\w+\.\w+)$").items()}
    return tables, codes


def is_code_column(name, prefix):
    return bool(prefix) and name[len(prefix):].upper() in CODE_SUFFIXES
