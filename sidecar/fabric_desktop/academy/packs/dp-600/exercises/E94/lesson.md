# CALCULATE filters and context transition

Harbor Outfitters' Jackets buyer wants a column that always shows Jackets sales next to each category, and an average sales per product. Two first attempts gave numbers nobody could explain.

## What you'll do

Predict how a CALCULATE filter argument replaces or keeps an existing filter, and how context transition turns a row into a filter.

## The lab model

Harbor Outfitters' lab model has these tables (synthetic, seeded):

- **Sales**: one row per order line, with `OrderDate`, `ShipDate`, `ProductKey`, `Region`, `Qty`, `UnitPrice` and `Amount` (`Qty * UnitPrice`). Measures `[Sales Amount] = SUM(Sales[Amount])` and `[Quantity] = SUM(Sales[Qty])`.
- **Product**: Trail Pack and Day Pack (Bags), Rain Shell and Fleece (Jackets), Headlamp (Gear).
- **Date**: every day of 2024 and 2025, with `Year`, `YearMonth` (like `2025-03`), `MonthIndex` and `Quarter`. It's marked as the date table. `Sales[OrderDate]` relates to it (active) and `Sales[ShipDate]` too (inactive).
- **Region**, **Inventory** (month-end stock counts), **Budget** (per category and year, no relationships) and **Security** (which regions each manager sees).

The rows this exercise needs:

Sales Amount by category, all years: Bags 1,090, Jackets 1,105, Gear 440.

## Notes

- A CALCULATE filter such as `'Product'[Category] = "Jackets"` replaces any filter on that column in the current context.
- `KEEPFILTERS` intersects the new filter with the existing one instead of replacing it.
- Referencing a measure inside an iterator triggers context transition: the current row becomes a filter, as if wrapped in CALCULATE. A plain `SUM` inside the iterator doesn't, so it sees every row each time.

### Query 1

```dax
EVALUATE
SUMMARIZECOLUMNS (
    'Product'[Category],
    "Sales", [Sales Amount],
    "Jackets", CALCULATE ( [Sales Amount], 'Product'[Category] = "Jackets" ),
    "Jackets kept", CALCULATE ( [Sales Amount], KEEPFILTERS ( 'Product'[Category] = "Jackets" ) )
)
ORDER BY 'Product'[Category]
```

### Query 2

```dax
EVALUATE
ROW (
    "Per product", AVERAGEX ( 'Product', [Sales Amount] ),
    "No transition", AVERAGEX ( 'Product', SUM ( Sales[Amount] ) )
)
```

## Common mistakes

- Expecting a CALCULATE filter to add to the row's filter rather than replace it.
- Putting SUM(...) instead of a measure inside an iterator and getting the grand total on every row.
- Reaching for FILTER(ALL(...)) where a simple column filter would do.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can predict CALCULATE's filter replacement, KEEPFILTERS and context transition.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.

## Sources

- [CALCULATE](https://learn.microsoft.com/dax/calculate-function-dax)
- [KEEPFILTERS](https://learn.microsoft.com/dax/keepfilters-function-dax)
