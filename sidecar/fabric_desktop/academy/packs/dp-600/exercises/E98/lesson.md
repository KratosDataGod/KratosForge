# Percent of total: ALL, ALLSELECTED, REMOVEFILTERS

Harbor Outfitters' category report has a slicer. Managers want each category's share of all 2025 sales, and also its share of just the categories they've selected.

## What you'll do

Write percent-of-total measures that remove or restore filters, and predict how a slicer selection changes them.

## The lab model

Harbor Outfitters' lab model has these tables (synthetic, seeded):

- **Sales**: one row per order line, with `OrderDate`, `ShipDate`, `ProductKey`, `Region`, `Qty`, `UnitPrice` and `Amount` (`Qty * UnitPrice`). Measures `[Sales Amount] = SUM(Sales[Amount])` and `[Quantity] = SUM(Sales[Qty])`.
- **Product**: Trail Pack and Day Pack (Bags), Rain Shell and Fleece (Jackets), Headlamp (Gear).
- **Date**: every day of 2024 and 2025, with `Year`, `YearMonth` (like `2025-03`), `MonthIndex` and `Quarter`. It's marked as the date table. `Sales[OrderDate]` relates to it (active) and `Sales[ShipDate]` too (inactive).
- **Region**, **Inventory** (month-end stock counts), **Budget** (per category and year, no relationships) and **Security** (which regions each manager sees).

The rows this exercise needs:

Sales Amount by category in 2025: Bags 605, Jackets 645, Gear 180; total 1,430.

## Notes

- `REMOVEFILTERS('Product'[Category])` (or `ALL` used as a CALCULATE modifier) removes every filter on the column, slicers included.
- `ALLSELECTED('Product'[Category])` removes the row's own filter but keeps what the slicer or query selected.
- `REMOVEFILTERS` can only be a CALCULATE modifier; `ALL` can also return a table.
- Here the `TREATAS` on Category plays the slicer's part, selecting Bags and Jackets.

### Query 1

```dax
EVALUATE
SUMMARIZECOLUMNS (
    'Product'[Category],
    TREATAS ( { 2025 }, 'Date'[Year] ),
    TREATAS ( { "Bags", "Jackets" }, 'Product'[Category] ),
    "Sales", [Sales Amount],
    "% of all", DIVIDE ( [Sales Amount], CALCULATE ( [Sales Amount], REMOVEFILTERS ( 'Product'[Category] ) ) ),
    "% of selected", DIVIDE ( [Sales Amount], CALCULATE ( [Sales Amount], ALLSELECTED ( 'Product'[Category] ) ) )
)
ORDER BY 'Product'[Category]
```

## Common mistakes

- Using ALL when managers expect the shares of the selected categories to add up to 100%.
- Removing filters from the whole Product table when only Category should change.
- Dividing with / and getting errors on empty totals.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can predict percent-of-total measures with REMOVEFILTERS, ALL and ALLSELECTED.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.

## Sources

- [ALLSELECTED](https://learn.microsoft.com/dax/allselected-function-dax)
- [REMOVEFILTERS](https://learn.microsoft.com/dax/removefilters-function-dax)
- [ALL](https://learn.microsoft.com/dax/all-function-dax)
