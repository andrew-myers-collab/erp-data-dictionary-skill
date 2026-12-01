# Joins

| From | To | Condition | Cardinality |
|---|---|---|---|
| ORDDTL | ORDHDR | ODORDN = OHORDN | many to one |
| ORDDTL | ITMMST | ODITEM = IMITEM | many to one |
| INVBAL | ITMMST | IBITEM = IMITEM | many to one |
| PODTL | POHDR | PDPON = PHPON | many to one |
| PODTL | ITMMST | PDITEM = IMITEM | many to one |
| PORCPT | POHDR | PRPON = PHPON | many to one |
| PORCPT | PODTL | PRPON+PRLINE = PDPON+PDLINE | many:1 |
| ORDDTL | INVBAL | ODITEM = IBITEM | many to many through the item |
| ORDDTL | PODTL | ODITEM = PDITEM | many to many through the item |

PORCPT also joins to PODTL on both PRPON = PDPON and PRLINE = PDLINE.
There is no direct key between an order line and a purchase order line.
Both link only through the item.

## Rule

Never join INVBAL or PODTL straight to ORDDTL. An item with two warehouse rows
doubles every order line. Sum INVBAL and PODTL per item in a subquery, then
LEFT JOIN the result. Use LEFT JOIN so items with no stock or no PO stay in.

```sql
LEFT JOIN (SELECT IBITEM, SUM(IBQOH - IBQAL - IBQHLD) AS avail
           FROM INVBAL GROUP BY IBITEM) v ON v.IBITEM = d.ODITEM
```
