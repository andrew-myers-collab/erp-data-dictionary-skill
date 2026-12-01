# Tables and columns

Types are SQLite types. Codes are in `codes.md`.

## ITMMST

Item master. One row per item.

| Column | Type | Meaning |
|---|---|---|
| IMITEM | TEXT | Item number. Primary key. Format DEMO-nnnn. |
| IMDESC | TEXT | Item description text. |
| IMUOM | TEXT | Unit of measure. See codes. |
| IMSTS | TEXT | Item status. See codes. |
| IMCOST | INTEGER | Standard unit cost in cents. |

## INVBAL

Inventory balance. One row per item and warehouse. An item may have no row.

| Column | Type | Meaning |
|---|---|---|
| IBITEM | TEXT | Item number. Joins to ITMMST.IMITEM. |
| IBWHS | TEXT | Warehouse code. W01 or W02. |
| IBQOH | INTEGER | Quantity on hand, in the item unit of measure. |
| IBQAL | INTEGER | Quantity allocated to open orders. |
| IBQHLD | INTEGER | Quantity on quality hold. Not usable. |

## ORDHDR

Sales order header. One row per order.

| Column | Type | Meaning |
|---|---|---|
| OHORDN | TEXT | Order number. Primary key. Format SOnnnnnn. |
| OHCUST | TEXT | Customer code. No customer table in this database. |
| OHODT | INTEGER | Order date, YYYYMMDD. |
| OHSTS | TEXT | Order status. See codes. |
| OHTYP | TEXT | Order type. See codes. |
| OHWHS | TEXT | Ship-from warehouse code. |

## ORDDTL

Sales order line. Primary key is ODORDN plus ODLINE.

| Column | Type | Meaning |
|---|---|---|
| ODORDN | TEXT | Order number. Joins to ORDHDR.OHORDN. |
| ODLINE | INTEGER | Line number within the order. |
| ODITEM | TEXT | Item number. Joins to ITMMST.IMITEM. |
| ODQORD | INTEGER | Quantity ordered on the line. |
| ODQSHP | INTEGER | Quantity shipped to date. |
| ODQCAN | INTEGER | Quantity cancelled on the line. |
| ODQBO | INTEGER | Legacy backorder quantity. Unreliable. See traps. |
| ODSTS | TEXT | Line status. See codes. |
| ODPRC | INTEGER | Unit price in cents. |
| ODRDT | INTEGER | Customer request date, YYYYMMDD. |

## POHDR

Purchase order header. One row per purchase order.

| Column | Type | Meaning |
|---|---|---|
| PHPON | TEXT | Purchase order number. Primary key. Format POnnnnnn. |
| PHVEND | TEXT | Vendor code. No vendor table in this database. |
| PHODT | INTEGER | Purchase order date, YYYYMMDD. |
| PHSTS | TEXT | Purchase order status. See codes. |

## PODTL

Purchase order line. Primary key is PDPON plus PDLINE.

| Column | Type | Meaning |
|---|---|---|
| PDPON | TEXT | Purchase order number. Joins to POHDR.PHPON. |
| PDLINE | INTEGER | Line number within the purchase order. |
| PDITEM | TEXT | Item number. Joins to ITMMST.IMITEM. |
| PDQORD | INTEGER | Quantity ordered from the vendor. |
| PDQRCV | INTEGER | Quantity received to date. |
| PDDUE | INTEGER | Vendor due date, YYYYMMDD. |
| PDSTS | TEXT | Purchase order line status. See codes. |

## PORCPT

Purchase order receipt. One row per delivery against a purchase order line.
A line can have several deliveries. Primary key is PRPON plus PRLINE plus PRSEQ.

| Column | Type | Meaning |
|---|---|---|
| PRPON | TEXT | Purchase order number. Joins to POHDR.PHPON. |
| PRLINE | INTEGER | Purchase order line number. With PRPON it joins to PODTL. |
| PRSEQ | INTEGER | Delivery sequence within the line. Starts at 1. |
| PRDATE | INTEGER | Date the delivery arrived, YYYYMMDD. |
| PRQTY | INTEGER | Quantity in this delivery. |
