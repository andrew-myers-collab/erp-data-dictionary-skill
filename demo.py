"""One-command demo: build the synthetic database, then run every tool.

The open backorder report runs first and prints exactly as before. Then the
drift linter, the two other task skills and the evaluation runner run on the
same database. The exit code is non-zero if any step fails.
"""
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
db = root / "data" / "erp_demo.db"
skills = root / "skills"


def step(title, *args):
    if title:
        print(f"\n=== {title} ===", flush=True)
    return subprocess.run([sys.executable, *map(str, args)]).returncode


codes = [step("", root / "src" / "make_db.py", db)]
codes.append(subprocess.run([sys.executable, str(skills / "open-backorder-report" / "scripts"
                             / "backorder_report.py"), str(db)]).returncode)
codes.append(step("Drift lint: dictionary vs database", root / "src" / "drift_lint.py", db))
codes.append(step("Inventory availability (short items only)",
                  skills / "inventory-availability" / "scripts" / "availability_report.py",
                  db, "--short-only"))
codes.append(step("PO on-time receipt", skills / "po-on-time-receipt" / "scripts"
                  / "on_time_report.py", db))
codes.append(step("Inventory aging (days since last receipt)", skills / "inventory-aging" / "scripts"
                  / "aging_report.py", db))
codes.append(step("Skill lint: check every SKILL.md", root / "src" / "skill_lint.py"))
codes.append(step("Backorder report with allocation across lines (ALLOC column)",
                  skills / "open-backorder-report" / "scripts" / "backorder_report.py", db,
                  "--allocate"))
base = root / "data" / "demo_baseline.json"
codes.append(step("Drift lint: save a code baseline, then compare with it",
                  root / "src" / "drift_lint.py", db, "--write-baseline", base))
codes.append(step("", root / "src" / "drift_lint.py", db, "--baseline", base))
base.unlink()
codes.append(step("Evals: reference answers", root / "evals" / "run_evals.py", db,
                  root / "evals" / "reference_answers.json"))
codes.append(step("Evals: reference answers, trap questions only", root / "evals" / "run_evals.py", db,
                  root / "evals" / "reference_answers.json", "--category", "trap"))
print("\n=== Evals: naive answers (some are wrong on purpose, exit 1 is expected) ===", flush=True)
subprocess.run([sys.executable, str(root / "evals" / "run_evals.py"), str(db),
                str(root / "evals" / "naive_answers.json")])
sys.exit(1 if any(codes) else 0)
