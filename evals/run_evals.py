"""Score SQL answers against the database.

questions.json holds 15 business questions with expected result rows.
The answers file maps a question id to one SELECT statement. The runner opens
the database read-only, runs each statement and compares the rows with the
expected rows. Numbers compare by value. Row order counts only for questions
marked "ordered". A missing, failing or non-SELECT answer scores zero.

Usage: py -3 evals/run_evals.py DB ANSWERS.json [--questions FILE] [--json]
Exit code 0 = all correct, 1 = some wrong, 2 = bad input.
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


def score(db, question, sql):
    """Return (passed, reason)."""
    if sql is None or not str(sql).strip():
        return False, "no answer"
    text = str(sql).strip().rstrip(";")
    if not text.lower().startswith(("select", "with")) or ";" in text:
        return False, "answer must be one SELECT statement"
    try:
        got = db.execute(text).fetchall()
    except sqlite3.Error as e:
        return False, f"SQL error: {e}"
    want = question["expected"]
    ordered = question.get("ordered", False)
    if norm_rows(got, ordered) == norm_rows(want, ordered):
        return True, "ok"
    return False, f"got {[list(r) for r in got][:5]}, expected {want[:5]}"


def run(db_path, answers, questions_path=HERE / "questions.json"):
    questions = json.loads(Path(questions_path).read_text(encoding="utf-8"))["questions"]
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True)
    results = []
    for q in questions:
        ok, why = score(db, q, answers.get(q["id"]))
        results.append({"id": q["id"], "passed": ok, "reason": why, "question": q["question"]})
    db.close()
    return results


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("db")
    ap.add_argument("answers")
    ap.add_argument("--questions", default=str(HERE / "questions.json"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        answers = json.loads(Path(a.answers).read_text(encoding="utf-8"))
        if not Path(a.db).is_file():
            raise FileNotFoundError(f"database not found: {a.db}")
        results = run(a.db, answers, a.questions)
    except (OSError, ValueError) as e:
        print(f"run_evals: {e}", file=sys.stderr)
        return 2
    passed = sum(r["passed"] for r in results)
    if a.json:
        print(json.dumps({"passed": passed, "total": len(results), "results": results}, indent=1))
    else:
        for r in results:
            print(f"[{'PASS' if r['passed'] else 'FAIL'}] {r['id']} {r['question'][:70]}")
            if not r["passed"]:
                print(f"       {r['reason']}")
        print(f"\nScore: {passed}/{len(results)}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
