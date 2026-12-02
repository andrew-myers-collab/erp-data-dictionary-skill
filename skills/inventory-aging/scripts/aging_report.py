"""Inventory aging report for the synthetic ERP database (stdlib only).

One row per item in ITMMST. The age is the number of days from the item's last
receipt to the as-of date. The last receipt is the latest PORCPT date on or
before the as-of date. PORCPT has no item column, so each receipt joins to
PODTL on the purchase order and line. Items with no receipt go to NO RECEIPT.

Buckets (days since last receipt): 0-30, 31-60, 61-90, 90+ (91 or more).

Usage: py -3 aging_report.py DB [--as-of YYYYMMDD] [--csv OUT.csv]
Exit code 0 = reconciled, 1 = reconciliation failed, 2 = bad input.
"""
import argparse
import csv
from datetime import datetime
from pathlib import Path
import sqlite3
import sys

BUCKETS = ["0-30", "31-60", "61-90", "90+", "NO RECEIPT"]

# Stock and last receipt are summed or maxed per item before the join, so the
# joins cannot multiply rows.
REPORT_SQL = """
SELECT i.IMITEM, i.IMUOM, i.IMSTS, COALESCE(s.qoh, 0), r.last_rcpt
FROM ITMMST i
LEFT JOIN (SELECT IBITEM, SUM(IBQOH) AS qoh FROM INVBAL GROUP BY IBITEM) s
       ON s.IBITEM = i.IMITEM
LEFT JOIN (SELECT d.PDITEM, MAX(p.PRDATE) AS last_rcpt
           FROM PORCPT p JOIN PODTL d ON d.PDPON = p.PRPON AND d.PDLINE = p.PRLINE
           WHERE p.PRDATE <= :asof
           GROUP BY d.PDITEM) r ON r.PDITEM = i.IMITEM
ORDER BY i.IMITEM
"""

# Independent bucket counts: day maths in SQL, no Python date code.
BUCKET_CHECK_SQL = """
SELECT COALESCE(SUM(n <= 30), 0), COALESCE(SUM(n BETWEEN 31 AND 60), 0),
       COALESCE(SUM(n BETWEEN 61 AND 90), 0), COALESCE(SUM(n > 90), 0),
       COALESCE(SUM(n IS NULL), 0)
FROM (SELECT CAST(ROUND(julianday(substr(:asof,1,4)||'-'||substr(:asof,5,2)||'-'||substr(:asof,7,2))
             - julianday(substr(l,1,4)||'-'||substr(l,5,2)||'-'||substr(l,7,2))) AS INTEGER) AS n
      FROM (SELECT i.IMITEM,
                   (SELECT MAX(p.PRDATE) FROM PORCPT p
                    WHERE p.PRDATE <= CAST(:asof AS INTEGER)
                      AND EXISTS (SELECT 1 FROM PODTL d WHERE d.PDPON = p.PRPON
                                  AND d.PDLINE = p.PRLINE AND d.PDITEM = i.IMITEM)) AS l
            FROM ITMMST i))
"""


def bucket(days):
    """Return the bucket name for a day count. None means no receipt."""
    if days is None:
        return "NO RECEIPT"
    if days <= 30:
        return "0-30"
    if days <= 60:
        return "31-60"
    if days <= 90:
        return "61-90"
    return "90+"


def parse_date(n):
    return datetime.strptime(str(n), "%Y%m%d").date()


def run(db_path, asof, csv_path=None):
    asof_d = parse_date(asof)
    db = sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)
    rows = db.execute(REPORT_SQL, {"asof": asof}).fetchall()
    n_items = db.execute("SELECT COUNT(*) FROM ITMMST").fetchone()[0]
    c_qoh = db.execute("SELECT COALESCE(SUM(IBQOH), 0) FROM INVBAL").fetchone()[0]
    c_rcpt = db.execute("SELECT COUNT(*) FROM PORCPT WHERE PRDATE <= ?", (asof,)).fetchone()[0]
    joined_rcpt = db.execute(
        "SELECT COUNT(*) FROM PORCPT p JOIN PODTL d ON d.PDPON = p.PRPON AND d.PDLINE = p.PRLINE "
        "WHERE p.PRDATE <= ?", (asof,)).fetchone()[0]
    c_none = db.execute(
        "SELECT COUNT(*) FROM ITMMST i WHERE NOT EXISTS (SELECT 1 FROM PORCPT p JOIN PODTL d "
        "ON d.PDPON = p.PRPON AND d.PDLINE = p.PRLINE WHERE d.PDITEM = i.IMITEM "
        "AND p.PRDATE <= ?)", (asof,)).fetchone()[0]
    c_buckets = tuple(db.execute(BUCKET_CHECK_SQL, {"asof": str(asof)}).fetchone())
    db.close()

    detail = []  # item, uom, status, on hand, last receipt, days, bucket
    for item, uom, sts, qoh, last in rows:
        days = (asof_d - parse_date(last)).days if last else None
        detail.append((item, uom, sts, qoh, last, days, bucket(days)))

    uoms = sorted({r[1] for r in detail})
    count = {b: 0 for b in BUCKETS}
    held = {b: {u: 0 for u in uoms} for b in BUCKETS}
    for r in detail:
        count[r[6]] += 1
        held[r[6]][r[1]] += r[3]

    checks = [
        ("every item listed once", len({r[0] for r in detail}), n_items),
        ("on hand total vs INVBAL", sum(r[3] for r in detail), c_qoh),
        ("receipts on or before as-of all join to PODTL", joined_rcpt, c_rcpt),
        ("one bucket per item (bucket counts sum to items)", sum(count.values()), n_items),
        ("NO RECEIPT items vs independent count", count["NO RECEIPT"], c_none),
        ("bucket counts vs independent SQL", tuple(count[b] for b in BUCKETS), c_buckets),
    ]

    print(f"Inventory aging | as-of {asof} | source {Path(db_path).name}")
    print(f"{'ITEM':<10}{'UOM':<4}{'ST':<3}{'ONHAND':>8}  {'LAST RCPT':<10}{'DAYS':>6}  BUCKET")
    for item, uom, sts, qoh, last, days, b in detail:
        print(f"{item:<10}{uom:<4}{sts:<3}{qoh:>8}  {last or '-':<10}"
              f"{'-' if days is None else days:>6}  {b}")
    print(f"\n{'BUCKET':<12}{'ITEMS':>6}" + "".join(f"{'ONHAND ' + u:>13}" for u in uoms))
    for b in BUCKETS:
        print(f"{b:<12}{count[b]:>6}" + "".join(f"{held[b][u]:>13}" for u in uoms))
    print(f"{'TOTAL':<12}{sum(count.values()):>6}"
          + "".join(f"{sum(held[b][u] for b in BUCKETS):>13}" for u in uoms))
    print("On hand is shown per unit of measure. Do not add EA and BX.")
    print("\nReconciliation:")
    ok = True
    for name, a, b in checks:
        good = a == b
        ok &= good
        print(f"  [{'PASS' if good else 'FAIL'}] {name}: {a} vs {b}")

    if csv_path:
        with open(csv_path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["item", "uom", "item_status", "on_hand", "last_receipt",
                        "days_since_receipt", "bucket"])
            w.writerows(detail)
    return ok


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("--as-of", type=int, default=20260430,
                    help="YYYYMMDD cut-off (default fixed for the demo)")
    ap.add_argument("--csv")
    a = ap.parse_args()
    try:
        parse_date(a.as_of)
        if not Path(a.db).is_file():
            raise FileNotFoundError(f"database not found: {a.db}")
        good = run(a.db, a.as_of, a.csv)
    except (ValueError, OSError, sqlite3.Error) as e:
        print(f"aging_report: {e}", file=sys.stderr)
        sys.exit(2)
    sys.exit(0 if good else 1)
