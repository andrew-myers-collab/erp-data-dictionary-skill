"""Build a small synthetic ERP SQLite database with legacy-style names.

All data is fake. The output is deterministic (fixed random seed).
Usage: py -3 src/make_db.py [path]   (default: data/erp_demo.db)
"""
import random
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE ITMMST (
  IMITEM TEXT PRIMARY KEY, IMDESC TEXT NOT NULL, IMUOM TEXT NOT NULL,
  IMSTS TEXT NOT NULL, IMCOST INTEGER NOT NULL
);
CREATE TABLE INVBAL (
  IBITEM TEXT NOT NULL, IBWHS TEXT NOT NULL, IBQOH INTEGER NOT NULL,
  IBQAL INTEGER NOT NULL, IBQHLD INTEGER NOT NULL,
  PRIMARY KEY (IBITEM, IBWHS)
);
CREATE TABLE ORDHDR (
  OHORDN TEXT PRIMARY KEY, OHCUST TEXT NOT NULL, OHODT INTEGER NOT NULL,
  OHSTS TEXT NOT NULL, OHTYP TEXT NOT NULL, OHWHS TEXT NOT NULL
);
CREATE TABLE ORDDTL (
  ODORDN TEXT NOT NULL, ODLINE INTEGER NOT NULL, ODITEM TEXT NOT NULL,
  ODQORD INTEGER NOT NULL, ODQSHP INTEGER NOT NULL, ODQCAN INTEGER NOT NULL,
  ODQBO INTEGER NOT NULL, ODSTS TEXT NOT NULL, ODPRC INTEGER NOT NULL,
  ODRDT INTEGER NOT NULL,
  PRIMARY KEY (ODORDN, ODLINE)
);
CREATE TABLE POHDR (
  PHPON TEXT PRIMARY KEY, PHVEND TEXT NOT NULL, PHODT INTEGER NOT NULL,
  PHSTS TEXT NOT NULL
);
CREATE TABLE PODTL (
  PDPON TEXT NOT NULL, PDLINE INTEGER NOT NULL, PDITEM TEXT NOT NULL,
  PDQORD INTEGER NOT NULL, PDQRCV INTEGER NOT NULL, PDDUE INTEGER NOT NULL,
  PDSTS TEXT NOT NULL,
  PRIMARY KEY (PDPON, PDLINE)
);
CREATE TABLE PORCPT (
  PRPON TEXT NOT NULL, PRLINE INTEGER NOT NULL, PRSEQ INTEGER NOT NULL,
  PRDATE INTEGER NOT NULL, PRQTY INTEGER NOT NULL,
  PRIMARY KEY (PRPON, PRLINE, PRSEQ)
);
"""

WAREHOUSES = ["W01", "W02"]
BASE = date(2026, 1, 5)


def ymd(d):
    return int(d.strftime("%Y%m%d"))


def build(path):
    rnd = random.Random(42)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)

    # Items: 30 fake items; a few discontinued or obsolete.
    items = []
    for i in range(1, 31):
        sts = "A" if i <= 24 else ("D" if i <= 28 else "O")
        uom = rnd.choice(["EA", "EA", "BX"])
        items.append((f"DEMO-{1000 + i}", f"Demo widget {i:02d}", uom, sts,
                      rnd.randint(150, 9000)))
    db.executemany("INSERT INTO ITMMST VALUES (?,?,?,?,?)", items)
    cost = {i[0]: i[4] for i in items}

    # Inventory: some items in both warehouses, some in none.
    for it in items[:27]:
        for wh in WAREHOUSES:
            if rnd.random() < 0.7:
                qoh = rnd.choice([0, 0, 5, 20, 60, 150])
                qal = min(qoh, rnd.choice([0, 0, 5, 10]))
                qhld = min(qoh - qal, rnd.choice([0, 0, 0, 5]))
                db.execute("INSERT INTO INVBAL VALUES (?,?,?,?,?)",
                           (it[0], wh, qoh, qal, qhld))

    # Orders and lines.
    for n in range(1, 61):
        ordn = f"SO{n:06d}"
        odt = BASE + timedelta(days=rnd.randint(0, 60))
        typ = "Q" if n % 15 == 0 else "S"
        sts = rnd.choices(["O", "H", "C", "X"], [60, 10, 22, 8])[0]
        if typ == "Q":
            sts = "O"
        db.execute("INSERT INTO ORDHDR VALUES (?,?,?,?,?,?)",
                   (ordn, f"CUST{rnd.randint(1, 12):03d}", ymd(odt), sts, typ,
                    rnd.choice(WAREHOUSES)))
        for ln in range(1, rnd.randint(1, 5) + 1):
            item = rnd.choice(items)[0]
            qord = rnd.choice([5, 10, 24, 50, 100])
            rdt = odt + timedelta(days=rnd.randint(5, 40))
            lsts = rnd.choices(["O", "P", "B", "S", "C"], [30, 20, 15, 25, 10])[0]
            qshp = qcan = qbo = 0
            if lsts == "P":
                qshp = qord // 2
            elif lsts == "B":
                qshp = rnd.choice([0, qord // 5])
                qbo = qord - qshp  # legacy field, kept only for B lines
            elif lsts == "S":
                qshp = qord
            elif lsts == "C":
                qcan = qord
            db.execute("INSERT INTO ORDDTL VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (ordn, ln, item, qord, qshp, qcan, qbo, lsts,
                        int(cost[item] * 1.4), ymd(rdt)))

    # Purchase orders.
    for n in range(1, 13):
        pon = f"PO{n:06d}"
        odt = BASE + timedelta(days=rnd.randint(0, 50))
        sts = rnd.choices(["O", "R", "C", "X"], [60, 15, 15, 10])[0]
        db.execute("INSERT INTO POHDR VALUES (?,?,?,?)",
                   (pon, f"VEND{rnd.randint(1, 4):02d}", ymd(odt), sts))
        for ln in range(1, rnd.randint(1, 3) + 1):
            item = rnd.choice(items)[0]
            qord = rnd.choice([50, 100, 200])
            due = odt + timedelta(days=rnd.randint(14, 70))
            lsts = {"O": rnd.choice(["O", "P"]), "R": "R", "C": "R", "X": "X"}[sts]
            qrcv = {"O": 0, "P": qord // 2, "R": qord, "X": 0}[lsts]
            db.execute("INSERT INTO PODTL VALUES (?,?,?,?,?,?,?)",
                       (pon, ln, item, qord, qrcv, ymd(due), lsts))
    add_receipts(db)
    db.commit()
    db.close()
    return path


def add_receipts(db):
    """Write receipt rows that sum to PDQRCV. Uses its own seed so the
    earlier tables stay identical to the first release."""
    rnd = random.Random(43)
    lines = db.execute("SELECT PDPON, PDLINE, PDQRCV, PDDUE FROM PODTL "
                       "WHERE PDQRCV > 0 ORDER BY PDPON, PDLINE").fetchall()
    for pon, ln, qrcv, due in lines:
        due_d = date(due // 10000, due // 100 % 100, due % 100)
        # Split about a third of the lines into two deliveries.
        parts = [qrcv] if rnd.random() < 0.65 else [qrcv // 2, qrcv - qrcv // 2]
        days = sorted(rnd.randint(-6, 14) for _ in parts)  # dates rise with seq
        for seq, (qty, off) in enumerate(zip(parts, days), 1):
            when = due_d + timedelta(days=off)
            db.execute("INSERT INTO PORCPT VALUES (?,?,?,?,?)",
                       (pon, ln, seq, ymd(when), qty))


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else \
        Path(__file__).resolve().parent.parent / "data" / "erp_demo.db"
    print(f"Wrote {build(out)}")
