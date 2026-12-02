"""Helper for the eval questions: compute expected rows from the reference SQL.

Nobody types expected rows by hand. A test compares the stored rows with the
rows this helper computes. To fill a new question, add it to questions.json
with an empty "expected" list, add its SQL to reference_answers.json, then run:

    py -3 tests/eval_helper.py --fill
"""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
EVALS = ROOT / "evals"
sys.path.insert(0, str(ROOT / "src"))
import make_db  # noqa: E402


def reference_rows(db_path, sql):
    """Run one reference SELECT on a read-only connection. Return a list of lists."""
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        return [list(r) for r in con.execute(sql).fetchall()]
    finally:
        con.close()


def fill(db_path):
    """Write expected rows for every question whose "expected" list is empty."""
    qfile = EVALS / "questions.json"
    data = json.loads(qfile.read_text(encoding="utf-8"))
    ref = json.loads((EVALS / "reference_answers.json").read_text(encoding="utf-8"))
    changed = []
    for q in data["questions"]:
        if not q["expected"]:
            q["expected"] = reference_rows(db_path, ref[q["id"]])
            changed.append(q["id"])
    if changed:
        qfile.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    return changed


if __name__ == "__main__":
    if "--fill" not in sys.argv:
        sys.exit(__doc__)
    with tempfile.TemporaryDirectory() as d:
        db = make_db.build(Path(d) / "demo.db")
        print("filled:", fill(db))
