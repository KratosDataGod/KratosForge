# Where a variable is evaluated: VAR inside an iterator

Harbor Outfitters pays a 10% bonus on each product that sold more than 300 in 2025. Two versions of the measure agree on every product row, but the totals are wildly different.

## What you'll do

Predict when a variable is evaluated, and why moving it outside an iterator changes the total.

## The lab model

Harbor Outfitters' lab model has these tables (synthetic, seeded):

- **Sales**: one row per order line, with `OrderDate`, `ShipDate`, `ProductKey`, `Region`, `Qty`, `UnitPrice` and `Amount` (`Qty * UnitPrice`). Measures `[Sales Amount] = SUM(Sales[Amount])` and `[Quantity] = SUM(Sales[Qty])`.
- **Product**: Trail Pack and Day Pack (Bags), Rain Shell and Fleece (Jackets), Headlamp (Gear).
- **Date**: every day of 2024 and 2025, with `Year`, `YearMonth` (like `2025-03`), `MonthIndex` and `Quarter`. It's marked as the date table. `Sales[OrderDate]` relates to it (active) and `Sales[ShipDate]` too (inactive).
- **Region**, **Inventory** (month-end stock counts), **Budget** (per category and year, no relationships) and **Security** (which regions each manager sees).

The rows this exercise needs:

| Product | Sales 2025 |
| --- | --- |
| Day Pack | 285 |
| Fleece | 285 |
| Headlamp | 180 |
| Rain Shell | 360 |
| Trail Pack | 320 |

All products in 2025: 1,430.

## Notes

- A variable is evaluated once, where it's defined, in the filter context there. After that it's a constant.
- Inside SUMX, `VAR ProductSales = [Sales Amount]` is evaluated for each product, after context transition.
- Defined before SUMX, it's evaluated once in the outer context. On the total row that's all products' sales, reused for every product.
- On a single-product row the outer context already is that product, so both versions agree there.

### Query 1

```dax
DEFINE
    MEASURE Sales[Bonus] =
        SUMX (
            VALUES ( 'Product'[Product] ),
            VAR ProductSales = [Sales Amount]
            RETURN IF ( ProductSales > 300, ProductSales * 0.1 )
        )
    MEASURE Sales[Bonus (VAR outside)] =
        VAR ProductSales = [Sales Amount]
        RETURN
            SUMX ( VALUES ( 'Product'[Product] ), IF ( ProductSales > 300, ProductSales * 0.1 ) )
EVALUATE
SUMMARIZECOLUMNS (
    ROLLUPADDISSUBTOTAL ( 'Product'[Product], "Is total" ),
    TREATAS ( { 2025 }, 'Date'[Year] ),
    "Sales", [Sales Amount], "Bonus", [Bonus], "VAR outside", [Bonus (VAR outside)]
)
ORDER BY [Is total], 'Product'[Product]
```

## Common mistakes

- Checking only product rows.
- Thinking a variable re-evaluates each time it's used.
- Moving a VAR out of an iterator to "avoid repeating work" when it depends on the current row.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can predict where a variable is evaluated relative to an iterator.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.

## Sources

- [VAR](https://learn.microsoft.com/dax/var-dax)
- [Use variables to improve your formulas](https://learn.microsoft.com/dax/best-practices/dax-variables)
- [SUMX](https://learn.microsoft.com/dax/sumx-function-dax)
