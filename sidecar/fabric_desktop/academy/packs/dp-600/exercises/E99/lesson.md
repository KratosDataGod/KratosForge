# ISINSCOPE: different results at each level of a hierarchy

Harbor Outfitters' matrix shows 2025 sales by category and product. Managers want a share column that means "share of my category" on product rows, "share of the year" on category subtotals, and stays empty on the grand total.

## What you'll do

Use ISINSCOPE to return a different calculation at each level of a matrix, and know why HASONEVALUE can get the level wrong.

## The lab model

Harbor Outfitters' lab model has these tables (synthetic, seeded):

- **Sales**: one row per order line, with `OrderDate`, `ShipDate`, `ProductKey`, `Region`, `Qty`, `UnitPrice` and `Amount` (`Qty * UnitPrice`). Measures `[Sales Amount] = SUM(Sales[Amount])` and `[Quantity] = SUM(Sales[Qty])`.
- **Product**: Trail Pack and Day Pack (Bags), Rain Shell and Fleece (Jackets), Headlamp (Gear).
- **Date**: every day of 2024 and 2025, with `Year`, `YearMonth` (like `2025-03`), `MonthIndex` and `Quarter`. It's marked as the date table. `Sales[OrderDate]` relates to it (active) and `Sales[ShipDate]` too (inactive).
- **Region**, **Inventory** (month-end stock counts), **Budget** (per category and year, no relationships) and **Security** (which regions each manager sees).

The rows this exercise needs:

| Category | Product | Sales 2025 |
| --- | --- | --- |
| Bags | Day Pack | 285 |
| Bags | Trail Pack | 320 |
| Gear | Headlamp | 180 |
| Jackets | Fleece | 285 |
| Jackets | Rain Shell | 360 |

Category totals in 2025: Bags 605, Jackets 645, Gear 180; year total 1,430.

## Notes

- `ISINSCOPE(column)` is TRUE when the column is a grouping level of the current row, as on a matrix row for that level.
- `ROLLUPADDISSUBTOTAL` in a query adds the subtotal and grand total rows a matrix shows, with TRUE/FALSE columns that mark them.
- On a product row both Product and Category are in scope, so test the lowest level first.
- `HASONEVALUE(column)` only says one value is filtered. A category with a single product has one product value on its subtotal row too.

### Query 1

```dax
DEFINE
    MEASURE Sales[Level] =
        IF ( ISINSCOPE ( 'Product'[Product] ), "Product",
            IF ( ISINSCOPE ( 'Product'[Category] ), "Category", "Total" ) )
    MEASURE Sales[Share of parent] =
        IF ( ISINSCOPE ( 'Product'[Product] ),
            DIVIDE ( [Sales Amount], CALCULATE ( [Sales Amount], REMOVEFILTERS ( 'Product'[Product] ) ) ),
            IF ( ISINSCOPE ( 'Product'[Category] ),
                DIVIDE ( [Sales Amount], CALCULATE ( [Sales Amount], REMOVEFILTERS ( 'Product'[Category], 'Product'[Product] ) ) ) ) )
EVALUATE
SUMMARIZECOLUMNS (
    ROLLUPADDISSUBTOTAL ( 'Product'[Category], "Category total", 'Product'[Product], "Product total" ),
    TREATAS ( { 2025 }, 'Date'[Year] ),
    "Sales", [Sales Amount], "Level", [Level], "Share", [Share of parent]
)
ORDER BY [Category total], 'Product'[Category], [Product total], 'Product'[Product]
```

## Common mistakes

- Testing Category before Product, so product rows get the category calculation.
- Using HASONEVALUE to detect the level.
- Dividing by a total that also removed the Year filter.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can predict measures that branch on ISINSCOPE at each level of a hierarchy.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.

## Sources

- [ISINSCOPE](https://learn.microsoft.com/dax/isinscope-function-dax)
- [HASONEVALUE](https://learn.microsoft.com/dax/hasonevalue-function-dax)
- [ROLLUPADDISSUBTOTAL](https://learn.microsoft.com/dax/rollupaddissubtotal-function-dax)
