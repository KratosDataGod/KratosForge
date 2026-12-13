# Virtual relationships with TREATAS: sales against budget

Harbor Outfitters' budget comes from finance as one row per category and year. It has no relationship to Product or Date, because it isn't at their grain. The report needs 2025 sales, budget and variance per category.

## What you'll do

Apply filters from dimensions to an unrelated table with TREATAS, and predict what happens without it.

## The lab model

Harbor Outfitters' lab model has these tables (synthetic, seeded):

- **Sales**: one row per order line, with `OrderDate`, `ShipDate`, `ProductKey`, `Region`, `Qty`, `UnitPrice` and `Amount` (`Qty * UnitPrice`). Measures `[Sales Amount] = SUM(Sales[Amount])` and `[Quantity] = SUM(Sales[Qty])`.
- **Product**: Trail Pack and Day Pack (Bags), Rain Shell and Fleece (Jackets), Headlamp (Gear).
- **Date**: every day of 2024 and 2025, with `Year`, `YearMonth` (like `2025-03`), `MonthIndex` and `Quarter`. It's marked as the date table. `Sales[OrderDate]` relates to it (active) and `Sales[ShipDate]` too (inactive).
- **Region**, **Inventory** (month-end stock counts), **Budget** (per category and year, no relationships) and **Security** (which regions each manager sees).

The rows this exercise needs:

| Category | Year | Budget |
| --- | --- | --- |
| Bags | 2024 | 800 |
| Jackets | 2024 | 1,000 |
| Gear | 2024 | 250 |
| Bags | 2025 | 900 |
| Jackets | 2025 | 1,200 |
| Gear | 2025 | 300 |

Sales Amount by category in 2025: Bags 605, Jackets 645, Gear 180.

## Notes

- `TREATAS(table, column)` applies the values of a table as a filter on a column of another table, as if a relationship existed.
- `VALUES('Product'[Category])` is the categories visible in the current row; TREATAS applies them to `Budget[Category]`.
- With no relationship and no TREATAS, nothing filters Budget, so every row shows the whole table's sum.
- Budget is at category and year grain. Showing it by product would repeat or need allocation.

### Query 1

```dax
DEFINE
    MEASURE Sales[Budget] =
        CALCULATE (
            SUM ( Budget[Budget] ),
            TREATAS ( VALUES ( 'Product'[Category] ), Budget[Category] ),
            TREATAS ( VALUES ( 'Date'[Year] ), Budget[Year] )
        )
    MEASURE Sales[Budget (no TREATAS)] = SUM ( Budget[Budget] )
    MEASURE Sales[Variance] = [Sales Amount] - [Budget]
EVALUATE
SUMMARIZECOLUMNS (
    'Product'[Category],
    TREATAS ( { 2025 }, 'Date'[Year] ),
    "Sales", [Sales Amount], "Budget", [Budget], "Plain sum", [Budget (no TREATAS)], "Variance", [Variance]
)
ORDER BY 'Product'[Category]
```

## Common mistakes

- Adding a many-to-many relationship at the wrong grain.
- Forgetting the Year, so each category shows both years' budgets.
- Treating the plain SUM as a budget.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can predict a budget measure that uses TREATAS over an unrelated table.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.

## Sources

- [TREATAS](https://learn.microsoft.com/dax/treatas-function-dax)
- [Model relationships](https://learn.microsoft.com/power-bi/transform-model/desktop-relationships-understand)
