"""Round 2 tests: 30 eval questions, eval detail report, inventory-aging, skill lint."""
import csv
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
SRC = ROOT / "src"
EVALS = ROOT / "evals"
AGING = ROOT / "skills" / "inventory-aging" / "scripts" / "aging_report.py"
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(EVALS))
sys.path.insert(0, str(AGING.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import aging_report  # noqa: E402
import eval_helper  # noqa: E402
import make_db  # noqa: E402
import run_evals  # noqa: E402
import skill_lint  # noqa: E402

CATEGORIES = {"join", "status", "units", "dates", "trap"}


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


def load(name):
    return json.loads((EVALS / name).read_text(encoding="utf-8"))


class EvalSet30Tests(Base):
    def test_reference_scores_30_of_30(self):
        res = run_evals.run(self.db_path, load("reference_answers.json"))
        self.assertEqual(len(res), 30)
        self.assertEqual([r["id"] for r in res if not r["passed"]], [])
        r = py(EVALS / "run_evals.py", self.db_path, EVALS / "reference_answers.json")
        self.assertEqual(r.returncode, 0)
        self.assertIn("Score: 30/30", r.stdout)

    def test_naive_scores_lower(self):
        res = run_evals.run(self.db_path, load("naive_answers.json"))
        passed = sum(r["passed"] for r in res)
        self.assertLess(passed, 30)
        # At least one new question gets a wrong answer, not only a missing one.
        naive = load("naive_answers.json")
        wrong_new = [r["id"] for r in res if int(r["id"][1:]) > 15
                     and not r["passed"] and r["id"] in naive]
        self.assertGreaterEqual(len(wrong_new), 5)

    def test_categories_listed(self):
        qs = load("questions.json")["questions"]
        self.assertEqual({q["category"] for q in qs}, CATEGORIES)
        for q in qs[15:]:
            self.assertIn(q["category"], CATEGORIES, q["id"])
        out = py(EVALS / "run_evals.py", self.db_path, EVALS / "reference_answers.json",
                 "--list-categories")
        self.assertEqual(out.returncode, 0)
        listed = {line.split()[0]: int(line.split()[1]) for line in out.stdout.splitlines()}
        self.assertEqual(set(listed), CATEGORIES)
        self.assertEqual(sum(listed.values()), 30)
        # Each category has three new questions (Q16 to Q30).
        for cat in CATEGORIES:
            self.assertEqual(sum(1 for q in qs[15:] if q["category"] == cat), 3, cat)

    def test_category_filter_works(self):
        qs = load("questions.json")["questions"]
        want = [q["id"] for q in qs if q["category"] == "dates"]
        res = run_evals.run(self.db_path, load("reference_answers.json"), category="dates")
        self.assertEqual([r["id"] for r in res], want)
        r = py(EVALS / "run_evals.py", self.db_path, EVALS / "reference_answers.json",
               "--category", "dates")
        self.assertEqual(r.returncode, 0)
        self.assertIn(f"Score: {len(want)}/{len(want)}", r.stdout)
        # Naive answers: the filter changes the score, not only the list.
        r = py(EVALS / "run_evals.py", self.db_path, EVALS / "naive_answers.json",
               "--category", "units")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(py(EVALS / "run_evals.py", self.db_path,
                            EVALS / "reference_answers.json", "--category", "nope").returncode, 2)

    def test_ids_unique_and_in_order(self):
        ids = [q["id"] for q in load("questions.json")["questions"]]
        self.assertEqual(len(set(ids)), len(ids))
        self.assertEqual(ids, [f"Q{n:02d}" for n in range(1, 31)])
        self.assertEqual(set(load("reference_answers.json")), set(ids))

    def test_expected_rows_come_from_reference_sql(self):
        ref = load("reference_answers.json")
        for q in load("questions.json")["questions"]:
            rows = eval_helper.reference_rows(self.db_path, ref[q["id"]])
            self.assertEqual(run_evals.norm_rows(rows, q.get("ordered", False)),
                             run_evals.norm_rows(q["expected"], q.get("ordered", False)), q["id"])


class EvalReportTests(Base):
    def qfile(self, questions):
        p = self.tmp / "q.json"
        p.write_text(json.dumps({"questions": questions}), encoding="utf-8")
        return p

    def test_report_shape(self):
        out = self.tmp / "report.json"
        r = py(EVALS / "run_evals.py", self.db_path, EVALS / "naive_answers.json",
               "--report", out)
        self.assertEqual(r.returncode, 1)
        rep = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(rep["total"], 30)
        self.assertEqual(rep["passed"], sum(x["passed"] for x in rep["results"]))
        for x in rep["results"]:
            self.assertEqual(set(x), {"id", "passed", "reason", "question", "category",
                                      "ordered", "got_rows", "expected_rows", "first_diff"})
        # A passing question has no diff. A running wrong answer has one.
        by = {x["id"]: x for x in rep["results"]}
        self.assertIsNone(by["Q01"]["first_diff"])
        self.assertEqual(by["Q02"]["first_diff"], {"index": 0, "got": [38], "expected": [34]})
        # The --json stdout keeps the old keys only.
        j = json.loads(py(EVALS / "run_evals.py", self.db_path, EVALS / "naive_answers.json",
                          "--json", "--report", out).stdout)
        self.assertEqual(set(j["results"][0]), {"id", "passed", "reason", "question"})

    def test_failing_answer_shows_first_differing_row(self):
        q = self.qfile([{"id": "A1", "question": "x", "expected": [[1], [2], [3]]}])
        res = run_evals.run(self.db_path, {"A1": "SELECT 1 UNION ALL SELECT 2 UNION ALL SELECT 9"},
                            q, detail=True)[0]
        self.assertFalse(res["passed"])
        self.assertEqual((res["got_rows"], res["expected_rows"]), (3, 3))
        self.assertEqual(res["first_diff"], {"index": 2, "got": [9], "expected": [3]})
        # A short answer shows a missing row on the got side.
        res = run_evals.run(self.db_path, {"A1": "SELECT 1"}, q, detail=True)[0]
        self.assertEqual(res["first_diff"], {"index": 1, "got": None, "expected": [2]})
        self.assertEqual((res["got_rows"], res["expected_rows"]), (1, 3))

    def test_ordered_question_reports_order_difference(self):
        rows = "SELECT 2 UNION ALL SELECT 1"
        ordered = self.qfile([{"id": "A1", "question": "x", "ordered": True,
                               "expected": [[1], [2]]}])
        res = run_evals.run(self.db_path, {"A1": rows}, ordered, detail=True)[0]
        self.assertFalse(res["passed"])
        self.assertTrue(res["ordered"])
        self.assertEqual(res["first_diff"], {"index": 0, "got": [2], "expected": [1]})
        loose = self.qfile([{"id": "A1", "question": "x", "ordered": False,
                             "expected": [[1], [2]]}])
        res = run_evals.run(self.db_path, {"A1": rows}, loose, detail=True)[0]
        self.assertTrue(res["passed"])
        self.assertIsNone(res["first_diff"])

    def test_missing_and_broken_answers(self):
        q = self.qfile([{"id": "A1", "question": "x", "expected": [[1]]},
                        {"id": "A2", "question": "y", "expected": [[1]]}])
        out = self.tmp / "missing.json"
        ans = self.tmp / "ans.json"
        ans.write_text(json.dumps({"A2": "SELECT * FROM NOPE"}), encoding="utf-8")
        r = py(EVALS / "run_evals.py", self.db_path, ans, "--questions", q, "--report", out)
        self.assertEqual(r.returncode, 1)
        res = {x["id"]: x for x in json.loads(out.read_text(encoding="utf-8"))["results"]}
        self.assertEqual(res["A1"]["reason"], "no answer")
        self.assertIsNone(res["A1"]["got_rows"])
        self.assertIsNone(res["A1"]["first_diff"])
        self.assertTrue(res["A2"]["reason"].startswith("SQL error"))
        self.assertIsNone(res["A2"]["got_rows"])
        self.assertEqual(res["A1"]["expected_rows"], 1)


def make_aging_db(path, receipts, stock=()):
    """Build a tiny database. receipts = list of (item, date). stock = (item, qoh)."""
    con = sqlite3.connect(path)
    con.executescript(make_db.SCHEMA)
    items = sorted({i for i, _ in receipts} | {i for i, _ in stock} | {"NONE-1"})
    for it in items:
        con.execute("INSERT INTO ITMMST VALUES (?,?,?,?,?)", (it, it, "EA", "A", 100))
    for n, (it, when) in enumerate(receipts, 1):
        con.execute("INSERT INTO POHDR VALUES (?,?,?,?)", (f"PO{n}", "V1", 20260101, "O"))
        con.execute("INSERT INTO PODTL VALUES (?,?,?,?,?,?,?)",
                    (f"PO{n}", 1, it, 10, 10, 20260101, "R"))
        con.execute("INSERT INTO PORCPT VALUES (?,?,?,?,?)", (f"PO{n}", 1, 1, when, 10))
    for it, q in stock:
        con.execute("INSERT INTO INVBAL VALUES (?,?,?,?,?)", (it, "W01", q, 0, 0))
    con.commit()
    con.close()


class AgingTests(Base):
    def run_csv(self, db, *extra):
        out = self.tmp / "aging.csv"
        r = py(AGING, db, *extra, "--csv", out)
        rows = {}
        if out.exists():
            with open(out, newline="") as f:
                rows = {x["item"]: x for x in csv.DictReader(f)}
            out.unlink()
        return r, rows

    def test_bucket_edges_30_31_90_91(self):
        f = aging_report.bucket
        self.assertEqual([f(30), f(31), f(60), f(61), f(90), f(91), f(0)],
                         ["0-30", "31-60", "31-60", "61-90", "61-90", "90+", "0-30"])
        # End to end with as-of 20260430: 30 days back is 20260331.
        p = self.tmp / "edges.db"
        make_aging_db(p, [("E30", 20260331), ("E31", 20260330),
                          ("E90", 20260130), ("E91", 20260129)])
        r, rows = self.run_csv(p, "--as-of", "20260430")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual({k: (v["days_since_receipt"], v["bucket"]) for k, v in rows.items()
                          if k != "NONE-1"},
                         {"E30": ("30", "0-30"), "E31": ("31", "31-60"),
                          "E90": ("90", "61-90"), "E91": ("91", "90+")})

    def test_item_with_no_receipt_goes_to_no_receipt(self):
        p = self.tmp / "norcpt.db"
        # LATE-1 has one receipt, but it is after the as-of date, so it does not count.
        make_aging_db(p, [("LATE-1", 20260501), ("OK-1", 20260420)], stock=[("NONE-1", 7)])
        r, rows = self.run_csv(p, "--as-of", "20260430")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(rows["NONE-1"]["bucket"], "NO RECEIPT")
        self.assertEqual(rows["NONE-1"]["last_receipt"], "")
        self.assertEqual(rows["NONE-1"]["on_hand"], "7")
        self.assertEqual(rows["LATE-1"]["bucket"], "NO RECEIPT")
        self.assertEqual(rows["OK-1"]["bucket"], "0-30")
        self.assertIn("NO RECEIPT", py(AGING, p).stdout)

    def test_reconciliation_passes_on_demo_data(self):
        r = py(AGING, self.db_path)
        self.assertEqual(r.returncode, 0, r.stdout)
        lines = [x for x in r.stdout.splitlines() if x.strip().startswith("[")]
        self.assertEqual(len(lines), 6)
        self.assertTrue(all(x.strip().startswith("[PASS]") for x in lines), r.stdout)
        # 30 items, every one in exactly one bucket, counts as seen in the demo data.
        self.assertRegex(r.stdout, r"TOTAL\s+30\s")
        self.assertRegex(r.stdout, r"NO RECEIPT\s+19\s")

    def test_default_as_of_is_fixed(self):
        a = py(AGING, self.db_path)
        b = py(AGING, self.db_path, "--as-of", "20260430")
        self.assertEqual(a.stdout, b.stdout)
        self.assertIn("as-of 20260430", a.stdout)

    def test_frontmatter_and_lint(self):
        skill = ROOT / "skills" / "inventory-aging"
        text = (skill / "SKILL.md").read_text(encoding="utf-8")
        m = re.match(r"---\n(.*?)\n---\n", text, re.S)
        self.assertIsNotNone(m)
        fm = dict(re.findall(r"^(\w+):\s*(.+)$", m.group(1), re.M))
        self.assertEqual(set(fm), {"name", "description"})
        self.assertEqual(fm["name"], "inventory-aging")
        self.assertTrue(0 < len(fm["description"]) <= 1024)
        self.assertEqual(skill_lint.lint_skill(skill), [])
        self.assertTrue((skill / "scripts" / "aging_report.py").is_file())

    def test_matches_eval_question(self):
        q = {x["id"]: x for x in load("questions.json")["questions"]}["Q27"]
        out = py(AGING, self.db_path, "--as-of", "20260430").stdout
        m = re.search(r"^31-60\s+(\d+)\s", out, re.M)
        self.assertEqual(int(m.group(1)), q["expected"][0][0])

    def test_exit_codes(self):
        self.assertEqual(py(AGING, self.db_path).returncode, 0)
        self.assertEqual(py(AGING, self.db_path, "--as-of", "20261340").returncode, 2)
        self.assertEqual(py(AGING, self.db_path, "--as-of", "abc").returncode, 2)
        self.assertEqual(py(AGING, self.tmp / "nope.db").returncode, 2)
        # Stock for an item that is not in ITMMST breaks the on hand reconciliation.
        bad = self.tmp / "bad.db"
        shutil.copy(self.db_path, bad)
        con = sqlite3.connect(bad)
        con.execute("INSERT INTO INVBAL VALUES ('GHOST', 'W01', 9, 0, 0)")
        con.commit()
        con.close()
        r = py(AGING, bad)
        self.assertEqual(r.returncode, 1)
        self.assertIn("[FAIL] on hand total vs INVBAL", r.stdout)
        # A receipt for a line that does not exist breaks the receipt check.
        bad2 = self.tmp / "bad2.db"
        shutil.copy(self.db_path, bad2)
        con = sqlite3.connect(bad2)
        con.execute("INSERT INTO PORCPT VALUES ('PO999999', 1, 1, 20260101, 5)")
        con.commit()
        con.close()
        r = py(AGING, bad2)
        self.assertEqual(r.returncode, 1)
        self.assertIn("[FAIL] receipts on or before as-of all join to PODTL", r.stdout)


class SkillLintTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def skill(self, folder, name=None, desc="Does one thing. Use when asked.", body="# T\n",
              files=()):
        d = self.tmp / folder
        d.mkdir()
        (d / "SKILL.md").write_text(
            f"---\nname: {name or folder}\ndescription: {desc}\n---\n\n{body}", encoding="utf-8")
        for rel in files:
            (d / rel).parent.mkdir(parents=True, exist_ok=True)
            (d / rel).write_text("x", encoding="utf-8")
        return d

    def lint(self):
        return py(SRC / "skill_lint.py", self.tmp)

    def kinds(self):
        return {k for _, k, _ in skill_lint.lint(self.tmp)}

    def test_good_tree(self):
        self.skill("good-skill", body="See `references/a.md` and [b](scripts/b.py).\n"
                   "```\nignored `references/none.md`\n```\n",
                   files=["references/a.md", "scripts/b.py"])
        self.skill("other-skill")
        r = self.lint()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("2 skill(s) checked, 0 finding(s)", r.stdout)
        # The real skills in this repo are clean too.
        real = py(SRC / "skill_lint.py")
        self.assertEqual(real.returncode, 0, real.stdout)

    def test_bad_name(self):
        self.skill("my-skill", name="My_Skill")
        self.skill("other-skill", name="different-name")
        self.skill("Upper", name="Upper")
        r = self.lint()
        self.assertEqual(r.returncode, 1)
        self.assertIn("BAD_NAME", r.stdout)
        self.assertIn("NAME_MISMATCH", r.stdout)
        self.assertEqual(self.kinds(), {"BAD_NAME", "NAME_MISMATCH"})

    def test_long_description(self):
        self.skill("ok-skill", desc="d" * 1024)
        self.assertEqual(self.lint().returncode, 0)
        self.skill("long-skill", desc="d" * 1025)
        self.skill("empty-skill", desc="")
        r = self.lint()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.kinds(), {"LONG_DESCRIPTION", "EMPTY_DESCRIPTION"})
        self.assertIn("1025", r.stdout)

    def test_broken_link(self):
        self.skill("link-skill", body="Read [guide](references/guide.md), `scripts/run.py` "
                   "and [site](https://example.com/x.md) and [top](#top).\n",
                   files=["scripts/run.py"])
        r = self.lint()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.kinds(), {"BROKEN_LINK"})
        self.assertIn("references/guide.md", r.stdout)
        self.assertNotIn("scripts/run.py is linked", r.stdout)
        self.assertNotIn("example.com", r.stdout)

    def test_missing_skill_md(self):
        self.skill("good-skill")
        (self.tmp / "empty-folder").mkdir()
        r = self.lint()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.kinds(), {"MISSING_SKILL_MD"})
        self.assertIn("empty-folder", r.stdout)

    def test_long_file_and_no_frontmatter(self):
        self.skill("big-skill", body="line\n" * 500)
        self.assertEqual(self.kinds(), {"LONG_SKILL_MD"})
        d = self.tmp / "plain-skill"
        d.mkdir()
        (d / "SKILL.md").write_text("# no frontmatter\n", encoding="utf-8")
        self.assertIn("NO_FRONTMATTER", self.kinds())

    def test_bad_input_exits_2(self):
        self.assertEqual(py(SRC / "skill_lint.py", self.tmp / "nope").returncode, 2)
        self.assertEqual(py(SRC / "skill_lint.py", self.tmp).returncode, 2)  # no skill folders


if __name__ == "__main__":
    unittest.main()
