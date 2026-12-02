"""Score SQL answers against the database.

questions.json holds 30 business questions with expected result rows. Each has
a category: join, status, units, dates or trap.
The answers file maps a question id to one SELECT statement. The runner opens
the database read-only, runs each statement and compares the rows with the
expected rows. Numbers compare by value. Row order counts only for questions
marked "ordered". A missing, failing or non-SELECT answer scores zero.

Usage: py -3 evals/run_evals.py DB ANSWERS.json [--questions FILE] [--json]
                                [--category NAME] [--list-categories]
                                [--report FILE]
--category scores only the questions in one category. --report writes a JSON
file with the pass flag, the row counts and the first differing row of each
question. Exit code 0 = all correct, 1 = some wrong, 2 = bad input.
"""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

HERE = Path(__file__).resolve().parent


def norm(v):
    """Make values comparable: numbers by value, everything else as text."""
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float)):
        return round(float(v), 6)
    return str(v)


def norm_rows(rows, ordered):
    out = [tuple(norm(v) for v in r) for r in rows]
    return out if ordered else sorted(out, key=repr)


def show(v):
    """Print a normalized number as an integer when it has no fraction."""
    return int(v) if isinstance(v, float) and v == int(v) else v


def first_diff(got, want, ordered):
    """Return the first position where two row lists differ, or None."""
    g, w = norm_rows(got, ordered), norm_rows(want, ordered)
    for i in range(max(len(g), len(w))):
        a = g[i] if i < len(g) else None
        b = w[i] if i < len(w) else None
        if a != b:
            fix = lambda r: None if r is None else [show(v) for v in r]  # noqa: E731
            return {"index": i, "got": fix(a), "expected": fix(b)}
    return None


def evaluate(db, question, sql):
    """Return a dict: passed, reason, and the rows the answer produced (or None)."""
    if sql is None or not str(sql).strip():
        return {"passed": False, "reason": "no answer", "got": None}
    text = str(sql).strip().rstrip(";")
    if not text.lower().startswith(("select", "with")) or ";" in text:
        return {"passed": False, "reason": "answer must be one SELECT statement", "got": None}
    try:
        got = db.execute(text).fetchall()
    except sqlite3.Error as e:
        return {"passed": False, "reason": f"SQL error: {e}", "got": None}
    want = question["expected"]
    ordered = question.get("ordered", False)
    if norm_rows(got, ordered) == norm_rows(want, ordered):
        return {"passed": True, "reason": "ok", "got": got}
    return {"passed": False, "got": got,
            "reason": f"got {[list(r) for r in got][:5]}, expected {want[:5]}"}


def score(db, question, sql):
    """Return (passed, reason)."""
    r = evaluate(db, question, sql)
    return r["passed"], r["reason"]


def load_questions(questions_path, category=None):
    questions = json.loads(Path(questions_path).read_text(encoding="utf-8"))["questions"]
    if category is not None:
        questions = [q for q in questions if q.get("category") == category]
    return questions


def run(db_path, answers, questions_path=HERE / "questions.json", category=None, detail=False):
    questions = load_questions(questions_path, category)
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True)
    results = []
    for q in questions:
        r = evaluate(db, q, answers.get(q["id"]))
        row = {"id": q["id"], "passed": r["passed"], "reason": r["reason"],
               "question": q["question"]}
        if detail:
            ordered = q.get("ordered", False)
            row.update({
                "category": q.get("category"),
                "ordered": ordered,
                "got_rows": None if r["got"] is None else len(r["got"]),
                "expected_rows": len(q["expected"]),
                "first_diff": None if r["got"] is None or r["passed"]
                else first_diff(r["got"], q["expected"], ordered),
            })
        results.append(row)
    db.close()
    return results


BASE_KEYS = ("id", "passed", "reason", "question")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("db")
    ap.add_argument("answers")
    ap.add_argument("--questions", default=str(HERE / "questions.json"))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--category", help="score only this category")
    ap.add_argument("--list-categories", action="store_true",
                    help="print the categories and question counts, then exit")
    ap.add_argument("--report", help="write a JSON detail report to this file")
    a = ap.parse_args(argv)
    try:
        if a.list_categories:
            counts = {}
            for q in load_questions(a.questions):
                counts[q.get("category", "(none)")] = counts.get(q.get("category", "(none)"), 0) + 1
            for name in sorted(counts):
                print(f"{name:<8}{counts[name]:>3}")
            return 0
        answers = json.loads(Path(a.answers).read_text(encoding="utf-8"))
        if not Path(a.db).is_file():
            raise FileNotFoundError(f"database not found: {a.db}")
        if a.category and not load_questions(a.questions, a.category):
            raise ValueError(f"no questions in category: {a.category}")
        results = run(a.db, answers, a.questions, a.category, detail=bool(a.report))
        passed = sum(r["passed"] for r in results)
        if a.report:
            Path(a.report).write_text(json.dumps(
                {"database": Path(a.db).name, "category": a.category, "passed": passed,
                 "total": len(results), "results": results}, indent=1) + "\n", encoding="utf-8")
    except (OSError, ValueError) as e:
        print(f"run_evals: {e}", file=sys.stderr)
        return 2
    if a.json:
        slim = [{k: r[k] for k in BASE_KEYS} for r in results]
        print(json.dumps({"passed": passed, "total": len(results), "results": slim}, indent=1))
    else:
        for r in results:
            print(f"[{'PASS' if r['passed'] else 'FAIL'}] {r['id']} {r['question'][:70]}")
            if not r["passed"]:
                print(f"       {r['reason']}")
        print(f"\nScore: {passed}/{len(results)}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
