"""Open backorder report for the synthetic ERP database (stdlib only).

A line is a backorder when its header is an open standard order, the line
is O/P/B, open qty > 0, and the request date is on or before the as-of date.
Open qty = ODQORD - ODQSHP - ODQCAN.  Money is integer cents until print.

Usage: py -3 backorder_report.py DB [--as-of YYYYMMDD] [--csv OUT.csv]
Exit code 0 = reconciled, 1 = reconciliation failed.
"""
import argparse
import csv
from pathlib import Path
import sqlite3
import sys

# One row per qualifying order line. Inventory and PO data are pre-summed per
# item in subqueries so the joins cannot multiply rows.
REPORT_SQL = """
SELECT d.ODORDN, d.ODLINE, h.OHCUST, d.ODITEM, i.IMDESC, i.IMSTS, d.ODSTS,
       d.ODRDT,
       d.ODQORD - d.ODQSHP - d.ODQCAN AS open_qty,
       (d.ODQORD - d.ODQSHP - d.ODQCAN) * d.ODPRC AS open_cents,
       COALESCE(v.avail, 0) AS avail_qty,
       COALESCE(p.inbound, 0) AS inbound_qty,
       p.first_due
FROM ORDDTL d
JOIN ORDHDR h ON h.OHORDN = d.ODORDN
JOIN ITMMST i ON i.IMITEM = d.ODITEM
LEFT JOIN (SELECT IBITEM, SUM(IBQOH - IBQAL - IBQHLD) AS avail
           FROM INVBAL GROUP BY IBITEM) v ON v.IBITEM = d.ODITEM
LEFT JOIN (SELECT x.PDITEM, SUM(x.PDQORD - x.PDQRCV) AS inbound,
                  MIN(x.PDDUE) AS first_due
           FROM PODTL x JOIN POHDR ph ON ph.PHPON = x.PDPON
           WHERE ph.PHSTS = 'O' AND x.PDSTS IN ('O', 'P')
           GROUP BY x.PDITEM) p ON p.PDITEM = d.ODITEM
WHERE h.OHSTS = 'O' AND h.OHTYP = 'S'
  AND d.ODSTS IN ('O', 'P', 'B')
  AND d.ODQORD - d.ODQSHP - d.ODQCAN > 0
  AND d.ODRDT <= :asof
ORDER BY d.ODRDT, d.ODORDN, d.ODLINE
"""

# Independent check: no joins, header test through EXISTS.
CHECK_SQL = """
SELECT COUNT(*), COALESCE(SUM(ODQORD - ODQSHP - ODQCAN), 0),
       COALESCE(SUM((ODQORD - ODQSHP - ODQCAN) * ODPRC), 0)
FROM ORDDTL d
WHERE EXISTS (SELECT 1 FROM ORDHDR h WHERE h.OHORDN = d.ODORDN
              AND h.OHSTS = 'O' AND h.OHTYP = 'S')
  AND ODSTS IN ('O', 'P', 'B') AND ODQORD - ODQSHP - ODQCAN > 0
  AND ODRDT <= :asof
"""


def classify_all(db, asof):
    """Give every ORDDTL row one reason (first match wins). Returns a counter."""
    counts = {}
    sql = """SELECT h.OHSTS, h.OHTYP, d.ODSTS, d.ODQORD - d.ODQSHP - d.ODQCAN,
                    d.ODRDT
             FROM ORDDTL d LEFT JOIN ORDHDR h ON h.OHORDN = d.ODORDN"""
    for hs, ht, ls, open_q, rdt in db.execute(sql):
        if hs is None:
            why = "orphan line (no header)"
        elif ht != "S":
            why = "header is a quote"
        elif hs != "O":
            why = f"header status {hs}"
        elif ls not in ("O", "P", "B"):
            why = f"line status {ls}"
        elif open_q <= 0:
            why = "no open qty"
        elif rdt > asof:
            why = "not yet due"
        else:
            why = "INCLUDED"
        counts[why] = counts.get(why, 0) + 1
    return counts


def run(db_path, asof, csv_path=None):
    db = sqlite3.connect(db_path)
    rows = db.execute(REPORT_SQL, {"asof": asof}).fetchall()
    n_chk, qty_chk, cents_chk = db.execute(CHECK_SQL, {"asof": asof}).fetchone()
    total_lines = db.execute("SELECT COUNT(*) FROM ORDDTL").fetchone()[0]
    reasons = classify_all(db, asof)

    qty = sum(r[8] for r in rows)
    cents = sum(r[9] for r in rows)
    keys = {(r[0], r[1]) for r in rows}
    checks = [
        ("row count vs independent count", len(rows), n_chk),
        ("no duplicate order lines", len(rows), len(keys)),
        ("open qty total", qty, qty_chk),
        ("open value total (cents)", cents, cents_chk),
        ("every ORDDTL row accounted for", sum(reasons.values()), total_lines),
        ("included rows in exclusion tally", reasons.get("INCLUDED", 0),
         len(rows)),
    ]

    print(f"Open backorder report | as-of {asof} | source {Path(db_path).name}")
    print(f"{'ORDER':<9}{'LN':>3} {'ITEM':<10}{'ST':<3}{'DUE':<9}"
          f"{'OPEN':>6}{'VALUE':>11}{'AVAIL':>7}{'INBND':>7} {'NEXT PO':<9} FILL")
    for r in rows:
        fill = "YES" if r[10] >= r[8] else ("PART" if r[10] > 0 else "NO")
        print(f"{r[0]:<9}{r[1]:>3} {r[3]:<10}{r[6]:<3}{r[7]:<9}{r[8]:>6}"
              f"{r[9] / 100:>11,.2f}{r[10]:>7}{r[11]:>7} {r[12] or '-':<9} {fill}")
    print(f"\nTotals: {len(rows)} lines, open qty {qty}, "
          f"open value {cents / 100:,.2f}")
    print("\nExcluded or included, all ORDDTL rows:")
    for why in sorted(reasons):
        print(f"  {why:<28}{reasons[why]:>5}")
    print(f"  {'TOTAL':<28}{sum(reasons.values()):>5}")
    print("\nReconciliation:")
    ok = True
    for name, a, b in checks:
        good = a == b
        ok &= good
        print(f"  [{'PASS' if good else 'FAIL'}] {name}: {a} vs {b}")

    if csv_path:
        with open(csv_path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["order", "line", "customer", "item", "description",
                        "item_status", "line_status", "request_date", "open_qty",
                        "open_cents", "avail_qty", "inbound_qty", "first_due"])
            w.writerows(rows)
    return ok


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("--as-of", type=int, default=20260315,
                    help="YYYYMMDD cut-off (default fixed for the demo)")
    ap.add_argument("--csv")
    a = ap.parse_args()
    sys.exit(0 if run(a.db, a.as_of, a.csv) else 1)
