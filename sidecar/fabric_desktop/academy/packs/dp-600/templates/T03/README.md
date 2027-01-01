# T03 Inventory semantic model (semi-additive)

Objectives 3.1.2 (Implement a star schema for a semantic model) and 3.1.4 (Write calculations that use DAX variables and functions, such as iterators, table filtering, windowing and information functions). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

An inventory star schema built on a periodic snapshot fact:

- **Inventory** (fact): one row per product, warehouse and snapshot day, holding the end-of-day quantity on hand. In a real model there is a row every day. The sample keeps two snapshot days a month (the 15th and the last day) for January to March 2025, so every number can be checked by hand.
- **Date**, **Product**, **Warehouse** (dimensions): each related one-to-many to Inventory, filtering in one direction.
- Quantity is semi-additive. You can add it across products and warehouses on one day. You can't add it across days, because each snapshot already holds the full balance. Adding January 15 and January 31 counts the same stock twice.

The measures, in the Inventory display folder:

- **On Hand** uses `LASTNONBLANKVALUE('Date'[Date], [Quantity (sum of rows)])`. It returns the total for the last date in the period that has a snapshot. This is the closing balance.
- **On Hand at Period End** uses `CALCULATE([Quantity (sum of rows)], LASTDATE('Date'[Date]))`. It returns the total on the last calendar date of the period. It's blank when that date has no snapshot, such as the year 2025 in the sample. Pick this one when a blank should warn that the period isn't closed yet. Pick On Hand when you want the latest known balance.
- **Average On Hand** uses AVERAGEX over the dates in the period that have a snapshot, averaging the daily totals.
- **Opening Balance** is On Hand for all dates before the period starts. It's the closing balance of the previous snapshot, so it's blank for January.
- **Quantity (sum of rows)** is a plain SUM. It's hidden and kept so you can see the wrong number and so the other measures can reuse it.

On Hand assumes every product and warehouse has a row on every snapshot day. If a combination is missing on the last day, the total uses that day anyway and leaves the missing stock out. Load a 0 row when stock runs out.

## Sample totals to check

Daily totals across both products and warehouses: Jan 15 = 170, Jan 31 = 150, Feb 15 = 175, Feb 28 = 135, Mar 15 = 145, Mar 31 = 120.

| Period | On Hand | On Hand at Period End | Average On Hand | Opening Balance | Quantity (sum of rows), wrong |
| --- | --- | --- | --- | --- | --- |
| Jan 2025 | 150 | 150 | 160.00 | blank | 320 |
| Feb 2025 | 135 | 135 | 155.00 | 150 | 310 |
| Mar 2025 | 120 | 120 | 132.50 | 135 | 265 |
| Year 2025 | 120 | blank | 149.17 | blank | 895 |

April to December have no snapshots, so every measure is blank there.

At year level by product, On Hand is 70 for Trail Shoe and 50 for Rain Jacket. By warehouse it's 80 for North Depot and 40 for South Depot. Both add up to 120, because adding across products or warehouses is fine. The wrong sum shows 895 for the year, more than seven times the real closing stock.

## Files

- `tables/Inventory.tmdl`, `tables/Date.tmdl`, `tables/Product.tmdl`, `tables/Warehouse.tmdl`
- `relationships.tmdl`

## Next steps when you adapt it

- Swap each partition's sample rows for your source (a lakehouse or warehouse table).
- Mark Date as the date table in Power BI Desktop.
- Keep only one closing balance measure, or name both clearly so report authors know which one blanks open periods.
- If you need stock value, add a cost column and use SUMX over the snapshot rows inside the same patterns.

## Sources

- [Dimensional modeling in Microsoft Fabric Warehouse: Fact tables](https://learn.microsoft.com/en-us/fabric/data-warehouse/dimensional-modeling-fact-tables)
- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema)
- [LASTNONBLANKVALUE](https://learn.microsoft.com/en-us/dax/lastnonblankvalue-function-dax)
- [LASTDATE](https://learn.microsoft.com/en-us/dax/lastdate-function-dax)
- [AVERAGEX](https://learn.microsoft.com/en-us/dax/averagex-function-dax)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
