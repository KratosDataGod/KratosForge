# Filter a column, not a table: FILTER(ALL) vs a predicate

Harbor Outfitters' "Bags sales" measure was written two ways by two people. In a table by product, one version shows Bags sales on every product row and the other only on bag rows. The BI lead wants to know which is right and which is faster.

## What you'll do

Predict how a column predicate, FILTER over a whole table and KEEPFILTERS change the filter context, and pick the efficient form.

## The lab model

Harbor Outfitters' lab model has these tables (synthetic, seeded):

- **Sales**: one row per order line, with `OrderDate`, `ShipDate`, `ProductKey`, `Region`, `Qty`, `UnitPrice` and `Amount` (`Qty * UnitPrice`). Measures `[Sales Amount] = SUM(Sales[Amount])` and `[Quantity] = SUM(Sales[Qty])`.
- **Product**: Trail Pack and Day Pack (Bags), Rain Shell and Fleece (Jackets), Headlamp (Gear).
- **Date**: every day of 2024 and 2025, with `Year`, `YearMonth` (like `2025-03`), `MonthIndex` and `Quarter`. It's marked as the date table. `Sales[OrderDate]` relates to it (active) and `Sales[ShipDate]` too (inactive).
- **Region**, **Inventory** (month-end stock counts), **Budget** (per category and year, no relationships) and **Security** (which regions each manager sees).

The rows this exercise needs:

| Product | Category | Sales 2025 |
| --- | --- | --- |
| Day Pack | Bags | 285 |
| Fleece | Jackets | 285 |
| Headlamp | Gear | 180 |
| Rain Shell | Jackets | 360 |
| Trail Pack | Bags | 320 |

## Notes

- A predicate `'Product'[Category] = "Bags"` is shorthand for `FILTER(ALL('Product'[Category]), ...)`: it replaces the filter on Category only. Other Product filters, like the row's product, stay.
- `FILTER(ALL('Product'), ...)` removes every filter on the Product table, so the row's product is gone and every row shows all Bags.
- Filtering a whole table row by row is also slower than filtering one column: the engine can't use the column's compressed values directly.
- `KEEPFILTERS` intersects with the existing Category filter instead of replacing it: `CALCULATE ( [Sales Amount], KEEPFILTERS ( 'Product'[Category] = "Bags" ) )`.

### Query 1

```dax
DEFINE
    MEASURE Sales[Bags (predicate)] = CALCULATE ( [Sales Amount], 'Product'[Category] = "Bags" )
    MEASURE Sales[Bags (FILTER ALL)] = CALCULATE ( [Sales Amount], FILTER ( ALL ( 'Product' ), 'Product'[Category] = "Bags" ) )
EVALUATE
SUMMARIZECOLUMNS (
    'Product'[Product],
    TREATAS ( { 2025 }, 'Date'[Year] ),
    "Sales", [Sales Amount], "Predicate", [Bags (predicate)], "FILTER ALL", [Bags (FILTER ALL)]
)
ORDER BY 'Product'[Product]
```

## Common mistakes

- Filtering a whole table when one column would do.
- Expecting a predicate to keep an existing filter on the same column.
- Reading the FILTER ALL result as each product's Bags sales.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can predict column predicates, FILTER over a table and KEEPFILTERS in CALCULATE.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.

## Sources

- [Avoid using FILTER as a filter argument](https://learn.microsoft.com/dax/best-practices/dax-avoid-avoid-filter-as-filter-argument)
- [CALCULATE](https://learn.microsoft.com/dax/calculate-function-dax)
- [KEEPFILTERS](https://learn.microsoft.com/dax/keepfilters-function-dax)
