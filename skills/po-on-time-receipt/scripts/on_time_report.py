"""Purchase order on-time receipt report for the synthetic ERP database.

Rule: a PO line is on time when the received quantity reaches PDQORD on or
before the due date PDDUE. Delivery dates come from PORCPT, not from PDSTS.
Only deliveries dated on or before the as-of date count.

Scope: lines with PDQORD > 0, line status not X, header status not X, due
date on or before the as-of date. Each PODTL row gets one reason.
Outcomes: ON TIME, LATE (complete after due), OPEN LATE (not complete).

Usage: py -3 on_time_report.py DB [--as-of YYYYMMDD] [--csv OUT.csv]
Exit code 0 = reconciled, 1 = reconciliation failed.
"""
import argparse
import csv
from collections import defaultdict
from pathlib import Path
import sqlite3
import sys

LINE_SQL = """
SELECT d.PDPON, d.PDLINE, h.PHVEND, d.PDITEM, d.PDQORD, d.PDDUE,
       d.PDSTS, h.PHSTS
FROM PODTL d JOIN POHDR h ON h.PHPON = d.PDPON
ORDER BY d.PDPON, d.PDLINE
"""

# Independent check: SQL only, correlated subqueries, no Python accumulation.
CHECK_SQL = """
SELECT COUNT(*),
  COALESCE(SUM((SELECT COALESCE(SUM(r.PRQTY), 0) FROM PORCPT r
                WHERE r.PRPON = d.PDPON AND r.PRLINE = d.PDLINE
                  AND r.PRDATE <= d.PDDUE AND r.PRDATE <= :asof) >= d.PDQORD), 0)
FROM PODTL d
WHERE d.PDSTS <> 'X' AND d.PDQORD > 0 AND d.PDDUE <= :asof
  AND EXISTS (SELECT 1 FROM POHDR h WHERE h.PHPON = d.PDPON AND h.PHSTS <> 'X')
"""


def complete_date(receipts, need):
    """Date when the running received total first reaches `need`, else None."""
    total = 0
    for when, qty in sorted(receipts):
        total += qty
        if total >= need:
            return when
    return None


def run(db_path, asof, csv_path=None):
    db = sqlite3.connect(db_path)
    rcpt = defaultdict(list)
    for pon, ln, when, qty in db.execute(
            "SELECT PRPON, PRLINE, PRDATE, PRQTY FROM PORCPT WHERE PRDATE <= ?", (asof,)):
        rcpt[(pon, ln)].append((when, qty))
    lines = db.execute(LINE_SQL).fetchall()
    chk_n, chk_ontime = db.execute(CHECK_SQL, {"asof": asof}).fetchone()
    total_lines = db.execute("SELECT COUNT(*) FROM PODTL").fetchone()[0]
    bad_sum = db.execute(
        "SELECT COUNT(*) FROM PODTL d WHERE d.PDQRCV <> (SELECT COALESCE(SUM(PRQTY), 0) "
        "FROM PORCPT r WHERE r.PRPON = d.PDPON AND r.PRLINE = d.PDLINE)").fetchone()[0]

    reasons = defaultdict(int)
    vend = defaultdict(lambda: {"n": 0, "on": 0, "late": 0, "open": 0, "days": 0})
    detail = []
    for pon, ln, v, item, qord, due, lsts, hsts in lines:
        if hsts == "X" or lsts == "X":
            reasons["cancelled"] += 1
            continue
        if qord <= 0:
            reasons["zero quantity"] += 1
            continue
        if due > asof:
            reasons["not yet due"] += 1
            continue
        done = complete_date(rcpt.get((pon, ln), []), qord)
        if done is None:
            out, days = "OPEN LATE", None
        elif done <= due:
            out, days = "ON TIME", 0
        else:
            out, days = "LATE", None
        reasons[out] += 1
        s = vend[v]
        s["n"] += 1
        s["on" if out == "ON TIME" else ("open" if out == "OPEN LATE" else "late")] += 1
        detail.append((pon, ln, v, item, qord, due, done or "", out))

    scored = len(detail)
    on_time = reasons["ON TIME"]
    checks = [
        ("scored lines vs independent count", scored, chk_n),
        ("on-time lines vs independent count", on_time, chk_ontime),
        ("every PODTL row accounted for", sum(reasons.values()), total_lines),
        ("on time + late + open late = scored",
         on_time + reasons["LATE"] + reasons["OPEN LATE"], scored),
        ("vendor rows sum to scored lines", sum(s["n"] for s in vend.values()), scored),
        ("PDQRCV equals sum of PORCPT (lines that differ)", bad_sum, 0),
    ]

    print(f"PO on-time receipt | as-of {asof} | source {Path(db_path).name}")
    print(f"{'VENDOR':<8}{'LINES':>6}{'ON TIME':>9}{'LATE':>6}{'OPEN LATE':>10}{'ON-TIME %':>11}")
    for v in sorted(vend):
        s = vend[v]
        print(f"{v:<8}{s['n']:>6}{s['on']:>9}{s['late']:>6}{s['open']:>10}"
              f"{s['on'] * 100 / s['n']:>10.1f}%")
    pct = on_time * 100 / scored if scored else 0.0
    print(f"{'TOTAL':<8}{scored:>6}{on_time:>9}{reasons['LATE']:>6}{reasons['OPEN LATE']:>10}"
          f"{pct:>10.1f}%")
    print("\nAll PODTL rows by outcome:")
    for why in sorted(reasons):
        print(f"  {why:<16}{reasons[why]:>5}")
    print(f"  {'TOTAL':<16}{sum(reasons.values()):>5}")
    print("\nReconciliation:")
    ok = True
    for name, a, b in checks:
        good = a == b
        ok &= good
        print(f"  [{'PASS' if good else 'FAIL'}] {name}: {a} vs {b}")

    if csv_path:
        with open(csv_path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["po", "line", "vendor", "item", "qty_ordered", "due",
                        "complete_date", "outcome"])
            w.writerows(detail)
    return ok


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("--as-of", type=int, default=20260430,
                    help="YYYYMMDD cut-off (default fixed for the demo)")
    ap.add_argument("--csv")
    a = ap.parse_args()
    sys.exit(0 if run(a.db, a.as_of, a.csv) else 1)
