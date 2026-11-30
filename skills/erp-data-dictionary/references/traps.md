# Common traps

1. **Quotes look like orders.** OHTYP = Q rows have OHSTS = O. Always filter OHTYP = S.
2. **Hold orders cannot ship.** OHSTS = H lines are not backorders. Report them apart if asked.
3. **Closed headers keep stale lines.** An OHSTS = C or X order can hold lines with
   ODSTS O, P or B. The header wins. Filter on the header first.
4. **ODQBO is unreliable.** It is filled only for ODSTS = B lines and is zero on
   partial lines that still owe quantity. Compute open quantity instead:
   `ODQORD - ODQSHP - ODQCAN`.
5. **Open is not backordered.** An open line with a future ODRDT is normal open demand.
   Call it a backorder only when ODRDT is on or before the as-of date.
6. **Join fan-out.** INVBAL has one row per warehouse. PODTL has many rows per item.
   Pre-aggregate. See `joins.md`.
7. **Available is not on hand.** Available = IBQOH - IBQAL - IBQHLD, summed over
   warehouses. Stock on hold is not available.
8. **Allocation is per item, not per line.** Several lines can want the same stock.
   Comparing each line to total availability overstates what can fill.
9. **PO status lives on two levels.** Count inbound only when PHSTS = O and PDSTS is O or P.
   Inbound quantity = PDQORD - PDQRCV.
10. **Dates are integers.** Compare as integers (YYYYMMDD). Zero is not a date.
11. **Money is cents.** Sum cents as integers. Divide once, at print.
12. **Units differ.** BX items count boxes. Do not add EA and BX quantities as one total.
13. **No customer or vendor tables.** OHCUST and PHVEND are bare codes. Do not invent names.
14. **PDQRCV has no date.** Receipt dates live only in PORCPT. A line is on time when
    the received quantity reaches PDQORD on or before PDDUE. Sum PRQTY by date; do not
    use the PDSTS code or the last delivery alone.
