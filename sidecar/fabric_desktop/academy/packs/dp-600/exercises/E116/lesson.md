# Read a query trace: storage engine and formula engine

A Harbor Outfitters measure is slow on the full model. The BI lead captures a query trace and sees long storage engine queries with callbacks. Before rewriting, the team needs to read the trace and be sure the rewrite returns the same numbers.

## What you'll do

Tell the storage engine from the formula engine in a query trace, spot a callback, and check a rewrite gives identical results.

## The lab model

Harbor Outfitters' lab model has these tables (synthetic, seeded):

- **Sales**: one row per order line, with `OrderDate`, `ShipDate`, `ProductKey`, `Region`, `Qty`, `UnitPrice` and `Amount` (`Qty * UnitPrice`). Measures `[Sales Amount] = SUM(Sales[Amount])` and `[Quantity] = SUM(Sales[Qty])`.
- **Product**: Trail Pack and Day Pack (Bags), Rain Shell and Fleece (Jackets), Headlamp (Gear).
- **Date**: every day of 2024 and 2025, with `Year`, `YearMonth` (like `2025-03`), `MonthIndex` and `Quarter`. It's marked as the date table. `Sales[OrderDate]` relates to it (active) and `Sales[ShipDate]` too (inactive).
- **Region**, **Inventory** (month-end stock counts), **Budget** (per category and year, no relationships) and **Security** (which regions each manager sees).

The rows this exercise needs:

Sales Amount for Bags, all years: 1,090. `Sales[Amount]` is `Qty * UnitPrice` on every row.

## Notes

- The storage engine (VertiPaq for import models) scans compressed columns, can use many threads and caches its results. Its queries show as xmSQL in a trace.
- The formula engine runs the rest of the DAX, works on the storage engine's results and runs on one thread.
- A `CallbackDataID` in an xmSQL query means the storage engine had to call the formula engine row by row for an expression it couldn't do itself. That's slow on big tables.
- Rewrite for speed only once the rewrite returns the same results. Query 1 checks both versions side by side.

### Query 1

```dax
DEFINE
    MEASURE Sales[Bags (row by row)] = SUMX ( FILTER ( Sales, RELATED ( 'Product'[Category] ) = "Bags" ), Sales[Qty] * Sales[UnitPrice] )
    MEASURE Sales[Bags (rewritten)] = CALCULATE ( [Sales Amount], 'Product'[Category] = "Bags" )
EVALUATE
ROW ( "Row by row", [Bags (row by row)], "Rewritten", [Bags (rewritten)] )
```

## Common mistakes

- Rewriting without comparing results.
- Reading total query time as all storage engine time.
- Assuming a callback is harmless because the small lab model is fast.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can read storage engine and formula engine work in a query trace and check a rewrite's results.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.
- How fast either version runs: the lab model is far too small to time, and timings vary by machine.

## Sources

- [Performance analyzer](https://learn.microsoft.com/power-bi/create-reports/desktop-performance-analyzer)
- [DAX query view](https://learn.microsoft.com/power-bi/transform-model/dax-query-view)
- [Avoid using FILTER as a filter argument](https://learn.microsoft.com/dax/best-practices/dax-avoid-avoid-filter-as-filter-argument)
