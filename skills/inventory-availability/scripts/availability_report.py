"""Inventory availability report for the synthetic ERP database (stdlib only).

One row per item in ITMMST. Available = IBQOH - IBQAL - IBQHLD, summed over
warehouses. Items with no INVBAL row show zero. Inbound is open purchase
order quantity (PHSTS O, PDSTS O or P): PDQORD - PDQRCV.

Usage: py -3 availability_report.py DB [--warehouse W01] [--item-status A]
                                       [--short-only] [--csv OUT.csv]
Exit code 0 = reconciled, 1 = reconciliation failed.
"""
import argparse
import csv
from pathlib import Path
import sqlite3
import sys

# Stock and inbound are pre-summed per item, so the joins cannot multiply rows.
# :whs is a warehouse code, or '' for all warehouses.
REPORT_SQL = """
SELECT i.IMITEM, i.IMDESC, i.IMUOM, i.IMSTS,
       COALESCE(s.qoh, 0), COALESCE(s.qal, 0), COALESCE(s.qhld, 0),
       COALESCE(s.nrows, 0), COALESCE(p.inbound, 0)
FROM ITMMST i
LEFT JOIN (SELECT IBITEM, SUM(IBQOH) AS qoh, SUM(IBQAL) AS qal,
                  SUM(IBQHLD) AS qhld, COUNT(*) AS nrows
           FROM INVBAL WHERE (:whs = '' OR IBWHS = :whs)
           GROUP BY IBITEM) s ON s.IBITEM = i.IMITEM
LEFT JOIN (SELECT x.PDITEM, SUM(x.PDQORD - x.PDQRCV) AS inbound
           FROM PODTL x JOIN POHDR ph ON ph.PHPON = x.PDPON
           WHERE ph.PHSTS = 'O' AND x.PDSTS IN ('O', 'P')
           GROUP BY x.PDITEM) p ON p.PDITEM = i.IMITEM
WHERE (:sts = '' OR i.IMSTS = :sts)
ORDER BY i.IMITEM
"""

# Independent totals: no joins to ITMMST and no grouping by item.
CHECK_SQL = """
SELECT COUNT(*), COALESCE(SUM(IBQOH), 0), COALESCE(SUM(IBQAL), 0),
       COALESCE(SUM(IBQHLD), 0), COALESCE(SUM(IBQOH - IBQAL - IBQHLD), 0)
FROM INVBAL
WHERE (:whs = '' OR IBWHS = :whs)
  AND (:sts = '' OR IBITEM IN (SELECT IMITEM FROM ITMMST WHERE IMSTS = :sts))
"""


def run(db_path, whs="", sts="", short_only=False, csv_path=None):
    db = sqlite3.connect(db_path)
    args = {"whs": whs, "sts": sts}
    rows = db.execute(REPORT_SQL, args).fetchall()
    n_bal, c_qoh, c_qal, c_qhld, c_avail = db.execute(CHECK_SQL, args).fetchone()
    n_items = db.execute("SELECT COUNT(*) FROM ITMMST WHERE (:sts = '' OR IMSTS = :sts)",
                         args).fetchone()[0]

    # Row = item, on hand, allocated, hold, balance rows, inbound, available.
    full = [r + (r[4] - r[5] - r[6],) for r in rows]
    negative = [r for r in full if r[9] < 0]
    shown = [r for r in full if r[9] <= 0] if short_only else full

    qoh = sum(r[4] for r in full)
    qal = sum(r[5] for r in full)
    qhld = sum(r[6] for r in full)
    avail = sum(r[9] for r in full)
    checks = [
        ("every item listed once", len({r[0] for r in full}), n_items),
        ("INVBAL rows accounted for", sum(r[7] for r in full), n_bal),
        ("on hand total", qoh, c_qoh),
        ("allocated total", qal, c_qal),
        ("hold total", qhld, c_qhld),
        ("available total", avail, c_avail),
        ("available = on hand - allocated - hold", avail, qoh - qal - qhld),
    ]

    print(f"Inventory availability | warehouse {whs or 'ALL'} | item status {sts or 'ALL'} "
          f"| source {Path(db_path).name}")
    print(f"{'ITEM':<10}{'UOM':<4}{'ST':<3}{'ONHAND':>8}{'ALLOC':>7}{'HOLD':>6}"
          f"{'AVAIL':>7}{'INBND':>7}  FLAG")
    for r in shown:
        flag = "NO STOCK RECORD" if r[7] == 0 else ("NEGATIVE" if r[9] < 0 else
               ("ZERO" if r[9] == 0 else ""))
        print(f"{r[0]:<10}{r[2]:<4}{r[3]:<3}{r[4]:>8}{r[5]:>7}{r[6]:>6}"
              f"{r[9]:>7}{r[8]:>7}  {flag}")
    print(f"\nItems listed {len(shown)} of {len(full)}. Totals over all {len(full)} items "
          f"(mixed EA and BX units): on hand {qoh}, allocated {qal}, hold {qhld}, "
          f"available {avail}")
    print(f"Items with no stock record: {sum(1 for r in full if r[7] == 0)}. "
          f"Negative available: {len(negative)}.")
    print("\nReconciliation:")
    ok = True
    for name, a, b in checks:
        good = a == b
        ok &= good
        print(f"  [{'PASS' if good else 'FAIL'}] {name}: {a} vs {b}")

    if csv_path:
        with open(csv_path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["item", "description", "uom", "item_status", "on_hand",
                        "allocated", "hold", "balance_rows", "inbound", "available"])
            w.writerows(shown)
    return ok


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("--warehouse", default="", help="W01 or W02 (default all)")
    ap.add_argument("--item-status", default="", help="A, D or O (default all)")
    ap.add_argument("--short-only", action="store_true",
                    help="list only items with zero or negative availability")
    ap.add_argument("--csv")
    a = ap.parse_args()
    sys.exit(0 if run(a.db, a.warehouse, a.item_status, a.short_only, a.csv) else 1)
