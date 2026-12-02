"""Tests for the drift linter, generator, ERD, task skills and eval runner."""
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
AVAIL = ROOT / "skills" / "inventory-availability" / "scripts" / "availability_report.py"
ONTIME = ROOT / "skills" / "po-on-time-receipt" / "scripts" / "on_time_report.py"
EVALS = ROOT / "evals"
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(EVALS))
import drift_lint  # noqa: E402
import gen_dictionary  # noqa: E402
import make_db  # noqa: E402
import make_erd  # noqa: E402
import run_evals  # noqa: E402
import schema_util as su  # noqa: E402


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

    def copy_db(self, name):
        p = self.tmp / name
        shutil.copy(self.db_path, p)
        return p

    def copy_refs(self, name):
        p = self.tmp / name
        shutil.copytree(REFS, p)
        return p


def kinds(findings, severity="error"):
    return {(f["kind"], f["target"]) for f in findings if f["severity"] == severity}


class DriftLintTests(Base):
    def lint(self, db_path, refs=REFS):
        return drift_lint.lint(self.ro(db_path), refs)

    def test_clean_database_has_no_findings(self):
        self.assertEqual(self.lint(self.db_path), [])

    def test_extra_column_and_extra_table(self):
        p = self.copy_db("a.db")
        con = sqlite3.connect(p)
        con.execute("ALTER TABLE ITMMST ADD COLUMN IMNEW TEXT")
        con.execute("CREATE TABLE NEWTBL (NTID INTEGER PRIMARY KEY)")
        con.commit()
        con.close()
        found = kinds(self.lint(p))
        self.assertIn(("EXTRA_COLUMN", "ITMMST.IMNEW"), found)
        self.assertIn(("EXTRA_TABLE", "NEWTBL"), found)

    def test_missing_table_and_missing_column(self):
        p = self.copy_db("b.db")
        con = sqlite3.connect(p)
        con.execute("DROP TABLE PORCPT")
        con.execute("ALTER TABLE ITMMST DROP COLUMN IMCOST")
        con.commit()
        con.close()
        found = kinds(self.lint(p))
        self.assertIn(("MISSING_TABLE", "PORCPT"), found)
        self.assertIn(("MISSING_COLUMN", "ITMMST.IMCOST"), found)

    def test_changed_type(self):
        refs = self.copy_refs("refs_type")
        f = refs / "tables.md"
        f.write_text(f.read_text(encoding="utf-8").replace(
            "| IMCOST | INTEGER |", "| IMCOST | TEXT |"), encoding="utf-8")
        found = drift_lint.lint(self.ro(self.db_path), refs)
        hit = [x for x in found if x["kind"] == "CHANGED_TYPE"]
        self.assertEqual([x["target"] for x in hit], ["ITMMST.IMCOST"])
        self.assertIn("documented TEXT, database INTEGER", hit[0]["detail"])

    def test_changed_column_order(self):
        refs = self.copy_refs("refs_order")
        f = refs / "tables.md"
        t = f.read_text(encoding="utf-8")
        a = "| IMDESC | TEXT | Item description text. |\n"
        b = "| IMUOM | TEXT | Unit of measure. See codes. |\n"
        f.write_text(t.replace(a + b, b + a), encoding="utf-8")
        found = drift_lint.lint(self.ro(self.db_path), refs)
        self.assertIn(("CHANGED_ORDER", "ITMMST"), kinds(found))

    def test_new_and_unused_codes(self):
        p = self.copy_db("c.db")
        con = sqlite3.connect(p)
        con.execute("UPDATE ORDHDR SET OHSTS='Z' WHERE OHORDN='SO000001'")
        con.commit()
        con.close()
        found = kinds(self.lint(p))
        self.assertIn(("EXTRA_CODE", "ORDHDR.OHSTS=Z"), found)
        # The only order that had this status may now be gone from the data.
        used = self.ro(p).execute(
            "SELECT COUNT(*) FROM ORDHDR WHERE OHSTS='X'").fetchone()[0]
        self.assertEqual(("MISSING_CODE", "ORDHDR.OHSTS=X") in found, used == 0)

    def test_documented_code_never_used(self):
        refs = self.copy_refs("refs_code")
        f = refs / "codes.md"
        f.write_text(f.read_text(encoding="utf-8").replace(
            "| X | Cancelled. |\n\n## ORDHDR.OHTYP",
            "| X | Cancelled. |\n| Z | Phantom code. |\n\n## ORDHDR.OHTYP"), encoding="utf-8")
        found = kinds(drift_lint.lint(self.ro(self.db_path), refs))
        self.assertIn(("MISSING_CODE", "ORDHDR.OHSTS=Z"), found)

    def test_status_column_without_code_section(self):
        p = self.copy_db("d.db")
        con = sqlite3.connect(p)
        con.execute("ALTER TABLE ITMMST ADD COLUMN IMTYP TEXT")
        con.commit()
        con.close()
        found = kinds(self.lint(p))
        self.assertIn(("UNDOCUMENTED_CODES", "ITMMST.IMTYP"), found)

    def test_cli_exit_codes(self):
        self.assertEqual(py(SRC / "drift_lint.py", self.db_path).returncode, 0)
        p = self.copy_db("e.db")
        con = sqlite3.connect(p)
        con.execute("CREATE TABLE NEWTBL (NTID INTEGER)")
        con.commit()
        con.close()
        r = py(SRC / "drift_lint.py", p)
        self.assertEqual(r.returncode, 1)
        self.assertIn("EXTRA_TABLE", r.stdout)
        out = json.loads(py(SRC / "drift_lint.py", p, "--json").stdout)
        self.assertEqual(out[0]["kind"], "EXTRA_TABLE")
        self.assertEqual(py(SRC / "drift_lint.py", self.tmp / "none.db").returncode, 2)

    def test_linter_does_not_modify_database(self):
        before = self.db_path.read_bytes()
        self.lint(self.db_path)
        self.assertEqual(before, self.db_path.read_bytes())


class GeneratorTests(Base):
    def generate(self, name):
        out = self.tmp / name
        files = gen_dictionary.build(self.ro(self.db_path))
        out.mkdir()
        for n, text in files.items():
            (out / n).write_text(text, encoding="utf-8")
        return out

    def test_skeleton_has_no_drift_errors_only_todo_warnings(self):
        out = self.generate("gen1")
        found = drift_lint.lint(self.ro(self.db_path), out)
        self.assertEqual(kinds(found), set())
        warns = [f for f in found if f["severity"] == "warn"]
        self.assertTrue(warns)
        self.assertTrue(all(f["kind"] == "UNFILLED_MEANING" for f in warns))
        cols = sum(len(c) for c in su.read_schema(self.ro(self.db_path)).values())
        self.assertEqual(len(warns), cols)

    def test_skeleton_matches_hand_written_structure(self):
        out = self.generate("gen2")
        gt, gc = su.parse_dictionary(out)
        ht, hc = su.parse_dictionary(REFS)
        self.assertEqual({t: [c[:2] for c in r] for t, r in gt.items()},
                         {t: [c[:2] for c in r] for t, r in ht.items()})
        self.assertEqual({k: set(v) for k, v in gc.items()}, {k: set(v) for k, v in hc.items()})

    def test_inferred_joins_match_documented_many_to_one_joins(self):
        out = self.generate("gen3")
        pat = r"^\| (\w+) \| (\w+) \| (\w+) = (\w+) \| many to one \|"
        gen = set(re.findall(pat, (out / "joins.md").read_text(encoding="utf-8"), re.M))
        doc = set(re.findall(pat, (REFS / "joins.md").read_text(encoding="utf-8"), re.M))
        self.assertEqual(gen, doc)
        self.assertEqual(len(gen), 6)

    def test_cli_refuses_overwrite_without_force(self):
        out = self.tmp / "gen4"
        self.assertEqual(py(SRC / "gen_dictionary.py", self.db_path, out).returncode, 0)
        r = py(SRC / "gen_dictionary.py", self.db_path, out)
        self.assertEqual(r.returncode, 2)
        self.assertIn("--force", r.stderr)
        self.assertEqual(py(SRC / "gen_dictionary.py", self.db_path, out, "--force").returncode, 0)

    def test_works_on_a_different_database(self):
        p = self.tmp / "shop.db"
        con = sqlite3.connect(p)
        con.executescript("""
            CREATE TABLE cust (c_id INTEGER PRIMARY KEY, c_name TEXT, c_sts TEXT);
            CREATE TABLE ord (o_id INTEGER PRIMARY KEY, o_cust INTEGER REFERENCES cust(c_id),
                              o_typ TEXT);
            INSERT INTO cust VALUES (1,'Acme Demo','A'),(2,'Zeta Demo','I');
            INSERT INTO ord VALUES (10,1,'W'),(11,2,'P');
        """)
        con.commit()
        con.close()
        out = self.tmp / "gen5"
        self.assertEqual(py(SRC / "gen_dictionary.py", p, out).returncode, 0)
        r = py(SRC / "drift_lint.py", p, "--refs", out)
        self.assertEqual(r.returncode, 0, r.stdout)
        t, c = su.parse_dictionary(out)
        self.assertEqual(set(t), {"cust", "ord"})
        self.assertEqual(set(c), {"cust.c_sts", "ord.o_typ"})  # prefix "c_" and "o_"
        self.assertIn("| ord | cust | o_cust = c_id | many to one |",
                      (out / "joins.md").read_text(encoding="utf-8"))
        self.assertIn('ord }o--|| cust : "o_cust = c_id"', make_erd.build(self.ro(p)))


class ErdTests(Base):
    def test_committed_diagram_is_current(self):
        want = make_erd.render(self.ro(self.db_path))
        got = (ROOT / "docs" / "erd.md").read_text(encoding="utf-8")
        self.assertEqual(got, want, "run: py -3 src/make_erd.py data/erp_demo.db")

    def test_every_table_column_and_join_is_drawn(self):
        db = self.ro(self.db_path)
        text = make_erd.build(db)
        self.assertTrue(text.startswith("erDiagram"))
        tables, _ = su.parse_dictionary(REFS)
        for t, cols in tables.items():
            block = re.search(rf"    {t} \{{\n(.*?)\n    \}}", text, re.S)
            self.assertIsNotNone(block, t)
            for c in cols:
                self.assertIn(f" {c[0]}", block.group(1), f"{t}.{c[0]}")
        pat = r"^\| (\w+) \| (\w+) \| (\w+) = (\w+) \| many to one \|"
        doc = re.findall(pat, (REFS / "joins.md").read_text(encoding="utf-8"), re.M)
        for a, b, ca, cb in doc:
            self.assertIn(f'    {a} }}o--|| {b} : "{ca} = {cb}"', text)
        self.assertEqual(text.count("}o--||"), len(doc))

    def test_primary_keys_are_marked(self):
        text = make_erd.build(self.ro(self.db_path))
        self.assertIn("TEXT IMITEM PK", text)
        for col in ("PRPON", "PRLINE", "PRSEQ"):
            self.assertRegex(text, rf"{col} PK")
        self.assertNotIn("IMDESC PK", text)


class AvailabilityTests(Base):
    def test_reconciles_and_matches_hand_query(self):
        r = py(AVAIL, self.db_path)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.count("[PASS]"), 7)
        self.assertNotIn("[FAIL]", r.stdout)
        con = sqlite3.connect(self.db_path)
        qoh, avail = con.execute("SELECT SUM(IBQOH), SUM(IBQOH-IBQAL-IBQHLD) FROM INVBAL").fetchone()
        none = con.execute("SELECT COUNT(*) FROM ITMMST WHERE IMITEM NOT IN "
                           "(SELECT IBITEM FROM INVBAL)").fetchone()[0]
        con.close()
        self.assertIn(f"on hand {qoh},", r.stdout)
        self.assertIn(f"available {avail}", r.stdout)
        self.assertIn(f"Items with no stock record: {none}.", r.stdout)

    def test_item_with_two_warehouse_rows_is_not_doubled(self):
        r = py(AVAIL, self.db_path)
        line = [x for x in r.stdout.splitlines() if x.startswith("DEMO-1003")][0]
        self.assertEqual(line.split()[3:7], ["20", "5", "0", "15"])

    def test_warehouse_filter_reconciles(self):
        r = py(AVAIL, self.db_path, "--warehouse", "W01", "--item-status", "A")
        self.assertEqual(r.returncode, 0, r.stdout)
        con = sqlite3.connect(self.db_path)
        qoh = con.execute("SELECT SUM(IBQOH) FROM INVBAL WHERE IBWHS='W01' AND IBITEM IN "
                          "(SELECT IMITEM FROM ITMMST WHERE IMSTS='A')").fetchone()[0]
        con.close()
        self.assertIn(f"on hand {qoh},", r.stdout)

    def test_short_only_lists_subset(self):
        r = py(AVAIL, self.db_path, "--short-only")
        self.assertEqual(r.returncode, 0)
        self.assertIn("Items listed 16 of 30", r.stdout)

    def test_stock_row_without_item_fails_reconciliation(self):
        p = self.tmp / "inv_bad.db"
        shutil.copy(self.db_path, p)
        con = sqlite3.connect(p)
        con.execute("INSERT INTO INVBAL VALUES ('GHOST-1','W01',10,0,0)")
        con.commit()
        con.close()
        r = py(AVAIL, p)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("[FAIL] INVBAL rows accounted for", r.stdout)


class OnTimeTests(Base):
    def test_reconciles_and_matches_hand_count(self):
        r = py(ONTIME, self.db_path)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.count("[PASS]"), 6)
        self.assertNotIn("[FAIL]", r.stdout)
        con = sqlite3.connect(self.db_path)
        n_ok = 0
        for pon, ln, qord, due in con.execute(
                "SELECT PDPON, PDLINE, PDQORD, PDDUE FROM PODTL WHERE PDSTS<>'X'"):
            got = con.execute("SELECT COALESCE(SUM(PRQTY),0) FROM PORCPT WHERE PRPON=? "
                              "AND PRLINE=? AND PRDATE<=?", (pon, ln, due)).fetchone()[0]
            n_ok += got >= qord
        con.close()
        self.assertRegex(r.stdout, rf"TOTAL\s+25\s+{n_ok}\s")

    def test_as_of_date_limits_scope(self):
        r = py(ONTIME, self.db_path, "--as-of", "20260315")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertRegex(r.stdout, r"TOTAL\s+13\s+3\s+2\s+8\s")
        self.assertIn("not yet due", r.stdout)

    def test_deliveries_after_as_of_do_not_count(self):
        # PO000010 line 3 completes on 20260319, after this as-of date.
        r = py(ONTIME, self.db_path, "--as-of", "20260316", "--csv", self.tmp / "o.csv")
        self.assertEqual(r.returncode, 0, r.stdout)
        rows = (self.tmp / "o.csv").read_text().splitlines()
        row = [x for x in rows if x.startswith("PO000010,3,")][0]
        self.assertTrue(row.endswith(",OPEN LATE"), row)

    def test_split_delivery_uses_date_quantity_is_reached(self):
        r = py(ONTIME, self.db_path, "--csv", self.tmp / "o2.csv")
        rows = {x.split(",")[0] + "-" + x.split(",")[1]: x
                for x in (self.tmp / "o2.csv").read_text().splitlines()}
        # PO000007 line 2: 50 on 20260309, 50 on 20260317, due 20260311 -> late.
        self.assertTrue(rows["PO000007-2"].endswith(",20260317,LATE"), rows["PO000007-2"])

    def test_receipt_total_mismatch_fails_reconciliation(self):
        p = self.tmp / "po_bad.db"
        shutil.copy(self.db_path, p)
        con = sqlite3.connect(p)
        con.execute("UPDATE PODTL SET PDQRCV = PDQRCV + 1 WHERE PDPON='PO000007' AND PDLINE=1")
        con.commit()
        con.close()
        r = py(ONTIME, p)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("[FAIL] PDQRCV equals sum of PORCPT", r.stdout)


class EvalTests(Base):
    def answers(self, name):
        return json.loads((EVALS / name).read_text(encoding="utf-8"))

    def test_thirty_unique_questions_with_expected_rows(self):
        qs = json.loads((EVALS / "questions.json").read_text(encoding="utf-8"))["questions"]
        self.assertEqual(len(qs), 30)
        self.assertEqual(len({q["id"] for q in qs}), 30)
        for q in qs:
            self.assertTrue(q["question"] and q["expected"], q["id"])

    def test_reference_answers_score_full_marks(self):
        res = run_evals.run(self.db_path, self.answers("reference_answers.json"))
        self.assertEqual([r["id"] for r in res if not r["passed"]], [])

    def test_naive_answers_fail_where_expected(self):
        res = run_evals.run(self.db_path, self.answers("naive_answers.json"))
        failed = {r["id"] for r in res if not r["passed"]}
        # Round 1 questions (Q01 to Q15) keep the same failures. The naive file
        # has no answer, or a wrong one, for every question from Q16 on.
        self.assertEqual({i for i in failed if int(i[1:]) <= 15},
                         {"Q02", "Q03", "Q05", "Q07", "Q09", "Q13"})

    def test_expected_values_agree_with_report_scripts(self):
        out = py(ROOT / "skills" / "open-backorder-report" / "scripts" / "backorder_report.py",
                 self.db_path, "--as-of", "20260315").stdout
        qs = {q["id"]: q["expected"][0][0] for q in json.loads(
            (EVALS / "questions.json").read_text(encoding="utf-8"))["questions"]}
        self.assertIn(f"Totals: {qs['Q04']} lines, open qty {qs['Q05']}, "
                      f"open value {qs['Q06'] / 100:,.2f}", out)
        out = py(ONTIME, self.db_path).stdout
        self.assertRegex(out, rf"TOTAL\s+\d+\s+{qs['Q14']}\s")

    def test_row_order_matters_only_when_marked(self):
        q = {"expected": [[1], [2]], "ordered": False}
        db = sqlite3.connect(":memory:")
        self.assertTrue(run_evals.score(db, q, "SELECT 2 UNION ALL SELECT 1")[0])
        q["ordered"] = True
        self.assertFalse(run_evals.score(db, q, "SELECT 2 UNION ALL SELECT 1")[0])
        self.assertTrue(run_evals.score(db, q, "SELECT 1 UNION ALL SELECT 2")[0])

    def test_numbers_compare_by_value(self):
        db = sqlite3.connect(":memory:")
        self.assertTrue(run_evals.score(db, {"expected": [[3]]}, "SELECT 3.0")[0])
        self.assertFalse(run_evals.score(db, {"expected": [[3]]}, "SELECT 3.5")[0])

    def test_writes_are_rejected_and_database_is_unchanged(self):
        before = self.db_path.read_bytes()
        res = run_evals.run(self.db_path, {"Q01": "DELETE FROM ITMMST",
                                           "Q02": "SELECT 1; DROP TABLE ITMMST",
                                           "Q03": "WITH x AS (SELECT 1) DELETE FROM ITMMST"})
        self.assertFalse(any(r["passed"] for r in res))
        self.assertEqual(before, self.db_path.read_bytes())
        con = sqlite3.connect(self.db_path)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM ITMMST").fetchone()[0], 30)
        con.close()

    def test_cli_exit_codes(self):
        ref, naive = EVALS / "reference_answers.json", EVALS / "naive_answers.json"
        r = py(EVALS / "run_evals.py", self.db_path, ref)
        self.assertEqual(r.returncode, 0)
        self.assertIn("Score: 30/30", r.stdout)
        r = py(EVALS / "run_evals.py", self.db_path, naive)
        self.assertEqual(r.returncode, 1)
        self.assertIn("Score: 9/30", r.stdout)
        self.assertEqual(py(EVALS / "run_evals.py", self.db_path, self.tmp / "x.json").returncode, 2)


if __name__ == "__main__":
    unittest.main()
