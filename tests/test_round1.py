"""Tests for round 1: composite joins, allocation, code shift hint, meaning checks."""
import importlib.util
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REFS = ROOT / "skills" / "erp-data-dictionary" / "references"
SRC = ROOT / "src"
REPORT = ROOT / "skills" / "open-backorder-report" / "scripts" / "backorder_report.py"
sys.path.insert(0, str(SRC))
import drift_lint  # noqa: E402
import gen_dictionary  # noqa: E402
import make_db  # noqa: E402
import make_erd  # noqa: E402
import schema_util as su  # noqa: E402

spec = importlib.util.spec_from_file_location("backorder_report", REPORT)
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)

COMPOSITE = ("PORCPT", "PODTL", ("PRPON", "PRLINE"), ("PDPON", "PDLINE"), "inferred")


def py(*args):
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.db_path = cls.tmp / "demo.db"
        make_db.build(cls.db_path)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def ro(self, path):
        con = su.connect_ro(path)
        self.addCleanup(con.close)
        return con

    def mem(self, sql):
        con = sqlite3.connect(":memory:")
        con.executescript(sql)
        self.addCleanup(con.close)
        return con


class CompositeJoinTests(Base):
    def test_porcpt_to_podtl_is_inferred(self):
        joins = su.infer_joins(self.ro(self.db_path))
        self.assertIn(COMPOSITE, joins)
        self.assertEqual([j for j in joins if len(j[2]) > 1], [COMPOSITE])

    def test_single_key_inference_is_unchanged(self):
        db = self.ro(self.db_path)
        old = su.find_relations(db, su.read_schema(db))
        new = [(c, p, cc[0], pc[0], s) for c, p, cc, pc, s in su.infer_joins(db) if len(cc) == 1]
        self.assertEqual(new, old)
        self.assertEqual(len(old), 6)

    def test_partial_overlap_is_not_inferred(self):
        db = self.mem("""
            CREATE TABLE pa (p_a TEXT, p_b INTEGER, p_x TEXT, PRIMARY KEY (p_a, p_b));
            CREATE TABLE part (q_a TEXT, q_n INTEGER);
            CREATE TABLE full (f_a TEXT, f_b INTEGER, f_n INTEGER);
        """)
        found = [(c, p) for c, p, cc, _pc, _s in su.infer_joins(db) if len(cc) > 1]
        self.assertEqual(found, [("full", "pa")])  # "part" holds only one key column

    def test_erd_shows_the_composite_edge(self):
        text = make_erd.build(self.ro(self.db_path))
        self.assertIn('    PORCPT }o..|| PODTL : "PRPON+PRLINE = PDPON+PDLINE"', text)
        self.assertEqual(text.count("}o--||"), 6)  # single-key edges are unchanged
        self.assertIn("PORCPT }o..|| PODTL", (ROOT / "docs" / "erd.md").read_text(encoding="utf-8"))

    def generated(self):
        return gen_dictionary.build(self.ro(self.db_path))["joins.md"]

    def test_generated_join_matches_the_hand_written_line(self):
        pat = r"^\| PORCPT \| PODTL \| (\S+ = \S+)(?: \(inferred\))? \| many:1 \|$"
        gen = re.findall(pat, self.generated(), re.M)
        doc = re.findall(pat, (REFS / "joins.md").read_text(encoding="utf-8"), re.M)
        self.assertEqual(gen, ["PRPON+PRLINE = PDPON+PDLINE"])
        self.assertEqual(gen, doc)
        self.assertIn("(inferred)", self.generated())

    def test_generated_output_parses_in_the_joins_format(self):
        rows = [ln for ln in self.generated().splitlines() if ln.startswith("| ")][1:]
        self.assertEqual(len(rows), 7)
        for ln in rows:
            self.assertRegex(ln, r"^\| \w+ \| \w+ \| [\w+]+ = [\w+]+( \(inferred\))? "
                                 r"\| (many to one|many:1) \|$")
        # The old strict pattern still finds exactly the six single-key joins.
        old = r"^\| (\w+) \| (\w+) \| (\w+) = (\w+) \| many to one \|"
        self.assertEqual(len(re.findall(old, self.generated(), re.M)), 6)


class AllocationTests(Base):
    def make(self, lines, stock=60):
        """Build a one-item database. lines: (order, line, qty, due)."""
        p = self.tmp / f"alloc{len(list(self.tmp.iterdir()))}.db"
        con = sqlite3.connect(p)
        con.executescript(make_db.SCHEMA)
        con.execute("INSERT INTO ITMMST VALUES ('DEMO-1',  'Demo widget', 'EA', 'A', 100)")
        con.execute("INSERT INTO INVBAL VALUES ('DEMO-1', 'W01', ?, 0, 0)", (stock,))
        for ordn, ln, qty, due in lines:
            con.execute("INSERT OR IGNORE INTO ORDHDR VALUES (?, 'CUST001', 20260101, 'O', 'S', 'W01')",
                        (ordn,))
            con.execute("INSERT INTO ORDDTL VALUES (?, ?, 'DEMO-1', ?, 0, 0, 0, 'O', 100, ?)",
                        (ordn, ln, qty, due))
        con.commit()
        con.close()
        return p

    def alloc(self, p):
        r = py(REPORT, p, "--allocate")
        self.assertEqual(r.returncode, 0, r.stdout)
        out = {}
        for ln in r.stdout.splitlines():
            m = re.match(r"^(SO\d+)\s+(\d+) .* (YES|PART|NO)\s+(YES|PART|NO)$", ln)
            if m:
                out[(m.group(1), int(m.group(2)))] = m.group(4)
        return out

    def test_two_competing_lines_share_the_stock(self):
        p = self.make([("SO000001", 1, 50, 20260201), ("SO000002", 1, 50, 20260202)])
        self.assertEqual(self.alloc(p), {("SO000001", 1): "YES", ("SO000002", 1): "PART"})
        # Each line alone fits the stock, so the old FILL flag says YES for both.
        self.assertEqual(py(REPORT, p).stdout.count(" YES\n"), 2)

    def test_due_date_order_wins_over_order_number(self):
        p = self.make([("SO000001", 1, 50, 20260210), ("SO000002", 1, 50, 20260205)])
        self.assertEqual(self.alloc(p), {("SO000002", 1): "YES", ("SO000001", 1): "PART"})

    def test_ties_go_by_order_number_then_line(self):
        p = self.make([("SO000002", 1, 40, 20260201), ("SO000001", 2, 40, 20260201),
                       ("SO000001", 1, 40, 20260201)])
        self.assertEqual(self.alloc(p), {("SO000001", 1): "YES", ("SO000001", 2): "PART",
                                         ("SO000002", 1): "NO"})

    def test_default_output_is_byte_identical(self):
        want = (ROOT / "tests" / "golden" / "backorder_default.txt").read_text(encoding="utf-8")
        named = self.tmp / "erp_demo.db"  # the report prints the file name
        shutil.copy(self.db_path, named)
        got = py(REPORT, named).stdout
        self.assertEqual(got, want)
        self.assertNotIn("ALLOC", got)

    def test_reconciliation_passes_with_allocation(self):
        r = py(REPORT, self.db_path, "--allocate")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(r.stdout.count("[PASS]"), 8)
        self.assertNotIn("[FAIL]", r.stdout)
        self.assertIn("ALLOC", r.stdout)
        self.assertEqual(py(REPORT, self.db_path).stdout.count("[PASS]"), 6)

    def test_allocated_qty_never_exceeds_stock(self):
        con = sqlite3.connect(self.db_path)
        self.addCleanup(con.close)
        rows = con.execute(report.REPORT_SQL, {"asof": 20260315}).fetchall()
        flags, given = report.allocate(rows)
        per_item, stock = {}, {}
        for r, g, f in zip(rows, given, flags):
            per_item[r[3]] = per_item.get(r[3], 0) + g
            stock[r[3]] = r[10]
            self.assertLessEqual(g, r[8])
            self.assertEqual(f == "NO", g == 0)
        self.assertTrue(per_item)
        for item, total in per_item.items():
            self.assertLessEqual(total, stock[item], item)


class CodeMovedTests(Base):
    TABLE = "CREATE TABLE t_x (t_id INTEGER PRIMARY KEY, t_sts TEXT, t_dt INTEGER);"

    def shares(self, n_a, n_b, dt=20260101):
        rows = [("A", dt)] * n_a + [("B", dt)] * n_b
        db = self.mem(self.TABLE)
        db.executemany("INSERT INTO t_x (t_sts, t_dt) VALUES (?, ?)", rows)
        return db

    def moved(self, old, new):
        return drift_lint.moved_findings(new, drift_lint.make_baseline(old))

    def test_no_change_is_clean(self):
        db = self.ro(self.db_path)
        self.assertEqual(drift_lint.moved_findings(db, drift_lint.make_baseline(db)), [])
        self.assertEqual(drift_lint.lint(db, REFS, drift_lint.make_baseline(db)), [])

    def test_planted_shift_is_flagged_as_a_hint(self):
        p = self.tmp / "moved.db"
        shutil.copy(self.db_path, p)
        con = sqlite3.connect(p)
        con.execute("UPDATE ORDHDR SET OHSTS='C' WHERE OHSTS='O' AND OHTYP='S'")  # share shift
        con.execute("UPDATE ORDHDR SET OHODT=20300101 WHERE OHORDN='SO000001'")  # range shift
        con.commit()
        con.close()
        found = drift_lint.moved_findings(self.ro(p), drift_lint.make_baseline(self.ro(self.db_path)))
        targets = {f["target"] for f in found}
        self.assertIn("ORDHDR.OHSTS=O", targets)
        self.assertIn("ORDHDR.OHSTS=C", targets)
        self.assertTrue(all(f["severity"] == "warn" and f["kind"] == "CODE_MOVED" for f in found))
        self.assertTrue(all("hint, not proof" in f["detail"] for f in found))

    def test_range_leaving_the_old_range_is_flagged(self):
        old = self.shares(60, 40)
        new = self.shares(60, 40)
        new.execute("UPDATE t_x SET t_dt = 20270101 WHERE rowid = 1")
        found = drift_lint.moved_findings(new, drift_lint.make_baseline(old))
        self.assertEqual([f["target"] for f in found], ["t_x.t_sts=A"])
        self.assertIn("t_dt range", found[0]["detail"])

    def test_threshold_boundary(self):
        old = self.shares(60, 40)
        self.assertEqual(self.moved(old, self.shares(35, 65)), [])  # exactly 25 points
        flagged = self.moved(old, self.shares(34, 66))  # 26 points
        self.assertEqual({f["target"] for f in flagged}, {"t_x.t_sts=A", "t_x.t_sts=B"})

    def test_missing_baseline_exits_2(self):
        r = py(SRC / "drift_lint.py", self.db_path, "--baseline", self.tmp / "none.json")
        self.assertEqual(r.returncode, 2)
        self.assertIn("baseline not found", r.stderr)
        bad = self.tmp / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        self.assertEqual(py(SRC / "drift_lint.py", self.db_path, "--baseline", bad).returncode, 2)

    def test_baseline_round_trip(self):
        f = self.tmp / "base.json"
        r = py(SRC / "drift_lint.py", self.db_path, "--write-baseline", f)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        saved = json.loads(f.read_text(encoding="utf-8"))
        self.assertEqual(saved, drift_lint.make_baseline(self.ro(self.db_path)))
        self.assertIn("ORDHDR.OHSTS", saved)
        r = py(SRC / "drift_lint.py", self.db_path, "--baseline", f)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertNotIn("CODE_MOVED", r.stdout)


class MeaningTests(Base):
    def find(self, rows, kind=None):
        found = drift_lint.meaning_findings({"T": rows})
        return [(f["kind"], f["target"]) for f in found if kind in (None, f["kind"])]

    def test_fewer_than_three_words_is_weak(self):
        rows = [("A", "TEXT", "Two words."), ("B", "TEXT", "Three words here.")]
        self.assertEqual(self.find(rows), [("WEAK_MEANING", "T.A")])

    def test_meaning_equal_to_column_name_is_weak(self):
        rows = [("IMDESC", "TEXT", "imdesc"), ("IMUOM", "TEXT", "IMUOM.")]
        self.assertEqual(self.find(rows), [("WEAK_MEANING", "T.IMDESC"),
                                           ("WEAK_MEANING", "T.IMUOM")])

    def test_placeholders_are_weak(self):
        rows = [("A", "TEXT", "TBD"), ("B", "TEXT", "n/a"), ("C", "TEXT", "-")]
        self.assertEqual(self.find(rows), [("WEAK_MEANING", f"T.{c}") for c in "ABC"])

    def test_same_meaning_in_one_table_is_a_duplicate(self):
        rows = [("A", "TEXT", "Date the order was made."), ("B", "TEXT", "Date the order was made."),
                ("C", "TEXT", "Date the order shipped.")]
        self.assertEqual(self.find(rows), [("DUP_MEANING", "T.B")])
        # The same text in two different tables is fine.
        both = drift_lint.meaning_findings({"T": rows[:1], "U": rows[1:2]})
        self.assertEqual(both, [])
        # Unfilled meanings are the job of UNFILLED_MEANING, not these checks.
        self.assertEqual(self.find([("A", "TEXT", "TODO"), ("B", "TEXT", "TODO")]), [])

    def test_shipped_dictionary_has_none_and_exit_code_stays_zero(self):
        found = drift_lint.lint(self.ro(self.db_path), REFS)
        self.assertEqual([f for f in found if f["kind"] in ("WEAK_MEANING", "DUP_MEANING")], [])
        refs = self.tmp / "weak_refs"
        shutil.copytree(REFS, refs)
        f = refs / "tables.md"
        f.write_text(f.read_text(encoding="utf-8").replace(
            "Item description text.", "TBD"), encoding="utf-8")
        r = py(SRC / "drift_lint.py", self.db_path, "--refs", refs)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("WEAK_MEANING", r.stdout)
        self.assertIn("0 error(s), 1 warning(s)", r.stdout)


if __name__ == "__main__":
    unittest.main()
