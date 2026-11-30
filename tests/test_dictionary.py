"""Check the data dictionary against the real schema and the report logic."""
import re
import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "skills" / "erp-data-dictionary" / "references"
REPORT = ROOT / "skills" / "open-backorder-report" / "scripts" / "backorder_report.py"
sys.path.insert(0, str(ROOT / "src"))
import make_db  # noqa: E402

SKIP_CELLS = ("Column", "Code")


def table_rows(path, header_re):
    """Return {section: [row cells]} for markdown tables under matching headers."""
    out, cur = {}, None
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(header_re, line)
        if m:
            cur = m.group(1)
            out[cur] = []
        elif cur and line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if cells[0] and cells[0] not in SKIP_CELLS and not set(cells[0]) <= set("-: "):
                out[cur].append(cells)
    return out


class DictionaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dbpath = ROOT / "data" / "test_erp.db"
        make_db.build(cls.dbpath)
        cls.db = sqlite3.connect(cls.dbpath)
        cls.tables = table_rows(REF / "tables.md", r"## (\w+)$")
        cls.codes = table_rows(REF / "codes.md", r"## (\w+\.\w+)$")

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.dbpath.unlink(missing_ok=True)

    def real_tables(self):
        return [r[0] for r in self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")]

    def test_every_table_documented_and_no_extra(self):
        self.assertEqual(sorted(self.real_tables()), sorted(self.tables))

    def test_columns_match_exactly(self):
        for t in self.real_tables():
            real = [r[1] for r in self.db.execute(f"PRAGMA table_info({t})")]
            self.assertEqual(real, [c[0] for c in self.tables[t]], f"columns differ in {t}")

    def test_documented_types_match(self):
        for t in self.real_tables():
            doc = {c[0]: c[1] for c in self.tables[t]}
            for _, name, typ, *_ in self.db.execute(f"PRAGMA table_info({t})"):
                self.assertEqual(doc[name], typ, f"{t}.{name}")

    def test_every_column_has_meaning_text(self):
        for t, rows in self.tables.items():
            for c in rows:
                self.assertEqual(len(c), 3, f"{t}.{c[0]}")
                self.assertTrue(c[2], f"empty meaning {t}.{c[0]}")

    def test_data_codes_all_documented_and_all_used(self):
        for key, rows in self.codes.items():
            t, col = key.split(".")
            actual = {r[0] for r in self.db.execute(f"SELECT DISTINCT {col} FROM {t}")}
            self.assertEqual(actual, {r[0] for r in rows}, f"code mismatch {key}")

    def test_status_columns_have_code_sections(self):
        for t in self.real_tables():
            for c in self.tables[t]:
                if c[0][2:] in ("STS", "TYP", "UOM"):
                    self.assertIn(f"{t}.{c[0]}", self.codes)

    def test_documented_joins_are_real_columns(self):
        text = (REF / "joins.md").read_text(encoding="utf-8")
        pairs = re.findall(r"^\| (\w+) \| (\w+) \| (\w+) = (\w+) \|", text, re.M)
        self.assertGreaterEqual(len(pairs), 7)
        for ta, tb, ca, cb in pairs:
            self.assertIn(ca, [c[0] for c in self.tables[ta]])
            self.assertIn(cb, [c[0] for c in self.tables[tb]])

    def test_no_orphans_on_documented_keys(self):
        q = "SELECT COUNT(*) FROM {a} WHERE {ca} NOT IN (SELECT {cb} FROM {b})"
        for a, ca, b, cb in [("ORDDTL", "ODORDN", "ORDHDR", "OHORDN"),
                             ("ORDDTL", "ODITEM", "ITMMST", "IMITEM"),
                             ("INVBAL", "IBITEM", "ITMMST", "IMITEM"),
                             ("PODTL", "PDPON", "POHDR", "PHPON"),
                             ("PODTL", "PDITEM", "ITMMST", "IMITEM")]:
            self.assertEqual(
                self.db.execute(q.format(a=a, ca=ca, b=b, cb=cb)).fetchone()[0], 0)

    def test_traps_claim_holds_in_data(self):
        one = lambda sql: self.db.execute(sql).fetchone()[0]
        # Trap 4: ODQBO is zero on a partial line that still owes quantity.
        self.assertGreater(one("SELECT COUNT(*) FROM ORDDTL WHERE ODSTS='P' AND ODQBO=0 "
                               "AND ODQORD-ODQSHP-ODQCAN>0"), 0)
        # Trap 3: closed or cancelled headers hold open lines.
        self.assertGreater(one("SELECT COUNT(*) FROM ORDDTL d JOIN ORDHDR h ON "
                               "h.OHORDN=d.ODORDN WHERE h.OHSTS IN ('C','X') "
                               "AND d.ODSTS IN ('O','P','B')"), 0)
        # Trap 1: quotes have status O.
        self.assertGreater(one("SELECT COUNT(*) FROM ORDHDR WHERE OHTYP='Q' AND OHSTS='O'"), 0)
        # Trap 6: an item has more than one INVBAL row.
        self.assertGreater(one("SELECT COUNT(*) FROM (SELECT IBITEM FROM INVBAL "
                               "GROUP BY IBITEM HAVING COUNT(*)>1)"), 0)


class SkillFileTests(unittest.TestCase):
    def test_skill_frontmatter_valid(self):
        dirs = [d for d in (ROOT / "skills").iterdir() if d.is_dir()]
        self.assertEqual(len(dirs), 2)
        for d in dirs:
            text = (d / "SKILL.md").read_text(encoding="utf-8")
            m = re.match(r"---\n(.*?)\n---\n", text, re.S)
            self.assertIsNotNone(m, f"no frontmatter in {d.name}")
            fm = dict(re.findall(r"^(\w+):\s*(.+)$", m.group(1), re.M))
            self.assertEqual(set(fm), {"name", "description"})
            self.assertEqual(fm["name"], d.name)
            self.assertRegex(fm["name"], r"^[a-z0-9-]{1,64}$")
            self.assertTrue(0 < len(fm["description"]) <= 1024)

    def test_referenced_files_exist(self):
        base = ROOT / "skills" / "erp-data-dictionary"
        text = (base / "SKILL.md").read_text(encoding="utf-8")
        refs = re.findall(r"`(references/[\w.]+)`", text)
        self.assertEqual(len(refs), 4)
        for ref in refs:
            self.assertTrue((base / ref).exists(), ref)


class ReportTests(unittest.TestCase):
    def run_report(self, db):
        return subprocess.run([sys.executable, str(REPORT), str(db), "--as-of", "20260315"],
                              capture_output=True, text=True)

    def test_report_reconciles_and_matches_hand_query(self):
        db = ROOT / "data" / "test_report.db"
        make_db.build(db)
        try:
            r = self.run_report(db)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(r.stdout.count("[PASS]"), 6)
            self.assertNotIn("[FAIL]", r.stdout)
            con = sqlite3.connect(db)
            n, q = con.execute(
                "SELECT COUNT(*), SUM(ODQORD-ODQSHP-ODQCAN) FROM ORDDTL d "
                "JOIN ORDHDR h ON h.OHORDN=d.ODORDN WHERE h.OHSTS='O' AND h.OHTYP='S' "
                "AND d.ODSTS IN ('O','P','B') AND ODQORD-ODQSHP-ODQCAN>0 "
                "AND ODRDT<=20260315").fetchone()
            con.close()
            self.assertIn(f"Totals: {n} lines, open qty {q},", r.stdout)
        finally:
            db.unlink(missing_ok=True)

    def test_orphan_line_is_reported_not_hidden(self):
        db = ROOT / "data" / "test_bad.db"
        make_db.build(db)
        con = sqlite3.connect(db)
        con.execute("INSERT INTO ORDDTL VALUES "
                    "('SO999999',1,'DEMO-1001',5,0,0,0,'O',100,20260101)")
        con.commit()
        con.close()
        try:
            r = self.run_report(db)
            self.assertIn("orphan line (no header)", r.stdout)
            self.assertEqual(r.returncode, 0, r.stdout)
        finally:
            db.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
