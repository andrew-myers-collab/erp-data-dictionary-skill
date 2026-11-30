# Status and type codes

Each section is TABLE.COLUMN. Every value in the data appears here.

## ITMMST.IMUOM

| Code | Meaning |
|---|---|
| EA | Each. |
| BX | Box. Quantity columns count boxes, not pieces. |

## ITMMST.IMSTS

| Code | Meaning |
|---|---|
| A | Active. Can be sold and bought. |
| D | Discontinued. Sell remaining stock. No new purchases. |
| O | Obsolete. Do not sell or buy. |

## ORDHDR.OHSTS

| Code | Meaning |
|---|---|
| O | Open. Order is released and can ship. |
| H | Hold. Credit or review hold. Cannot ship. |
| C | Closed. Order is finished. Line rows may still show old statuses. |
| X | Cancelled. |

## ORDHDR.OHTYP

| Code | Meaning |
|---|---|
| S | Standard sales order. |
| Q | Quote. Not a real demand. Quotes have status O. |

## ORDDTL.ODSTS

| Code | Meaning |
|---|---|
| O | Open. Nothing shipped yet. |
| P | Partial. Some quantity shipped. Some remains. |
| B | Backordered. Released but short at ship time. |
| S | Shipped complete. |
| C | Cancelled. ODQCAN holds the quantity. |

## POHDR.PHSTS

| Code | Meaning |
|---|---|
| O | Open. Some lines can still arrive. |
| R | Received. All lines received, not yet closed. |
| C | Closed. |
| X | Cancelled. |

## PODTL.PDSTS

| Code | Meaning |
|---|---|
| O | Open. Nothing received. |
| P | Partial. Some quantity received. |
| R | Received complete. |
| X | Cancelled. |
