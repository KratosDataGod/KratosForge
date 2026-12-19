# Fix a total that adds up averages

Harbor Outfitters' regional report shows the average order value per region, and every region looks right. The total row, though, shows an average order bigger than any region's. Someone wrote the measure with SUMX "so the total would work".

## What you'll do

Find why an iterator gives a wrong total for a non-additive measure, and predict the fixed and broken totals.

## The lab model

Harbor Outfitters' lab model has these tables (synthetic, seeded):

- **Sales**: one row per order line, with `OrderDate`, `ShipDate`, `ProductKey`, `Region`, `Qty`, `UnitPrice` and `Amount` (`Qty * UnitPrice`). Measures `[Sales Amount] = SUM(Sales[Amount])` and `[Quantity] = SUM(Sales[Qty])`.
- **Product**: Trail Pack and Day Pack (Bags), Rain Shell and Fleece (Jackets), Headlamp (Gear).
- **Date**: every day of 2024 and 2025, with `Year`, `YearMonth` (like `2025-03`), `MonthIndex` and `Quarter`. It's marked as the date table. `Sales[OrderDate]` relates to it (active) and `Sales[ShipDate]` too (inactive).
- **Region**, **Inventory** (month-end stock counts), **Budget** (per category and year, no relationships) and **Security** (which regions each manager sees).

The rows this exercise needs:

| Region | Sales Amount | Orders |
| --- | --- | --- |
| East | 1,050 | 7 |
| North | 585 | 5 |
| West | 1,000 | 6 |

All regions: 2,635 over 18 orders. Each Sales row is one order.

## Notes

- An average isn't additive: the total's average is total sales over total orders, not the sum or the mean of the regions' averages.
- `SUMX(VALUES('Region'[Region]), [Avg order])` evaluates the average once per region and adds the results, so the region rows look right and only the total is wrong.
- The fix is the plain `[Avg order]`: on the total row it divides total sales by total orders.

### Query 1

```dax
DEFINE
    MEASURE Sales[Orders] = COUNTROWS ( Sales )
    MEASURE Sales[Avg order] = DIVIDE ( [Sales Amount], [Orders] )
    MEASURE Sales[Avg order (report)] = SUMX ( VALUES ( 'Region'[Region] ), [Avg order] )
EVALUATE
SUMMARIZECOLUMNS (
    ROLLUPADDISSUBTOTAL ( 'Region'[Region], "Is total" ),
    "Orders", [Orders], "Avg order", [Avg order], "Report", [Avg order (report)]
)
ORDER BY [Is total], 'Region'[Region]
```

## Common mistakes

- Checking only the detail rows.
- Swapping SUMX for AVERAGEX: that averages the averages, which isn't weighted by orders.
- Rounding the region values before comparing.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can find and predict a wrong total from iterating a non-additive measure.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.

## Sources

- [SUMX](https://learn.microsoft.com/dax/sumx-function-dax)
- [AVERAGEX](https://learn.microsoft.com/dax/averagex-function-dax)
- [DIVIDE](https://learn.microsoft.com/dax/divide-function-dax)
