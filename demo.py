"""One-command demo: build the synthetic database, then run the report."""
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
db = root / "data" / "erp_demo.db"
subprocess.run([sys.executable, str(root / "src" / "make_db.py"), str(db)], check=True)
sys.exit(subprocess.run([sys.executable, str(root / "skills" / "open-backorder-report"
                         / "scripts" / "backorder_report.py"), str(db)]).returncode)
