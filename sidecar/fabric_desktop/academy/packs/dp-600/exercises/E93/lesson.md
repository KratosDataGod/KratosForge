# Iterators: weighted average price with SUMX

Harbor Outfitters' pricing team says the average selling price of bags looks too high. The report uses AVERAGE(Sales[UnitPrice]), which gives a one-unit line the same weight as a four-unit line.

## What you'll do

Use an iterator to compute a quantity-weighted average price, and predict how it differs from a simple average.

## The lab model

Harbor Outfitters' lab model has these tables (synthetic, seeded):

- **Sales**: one row per order line, with `OrderDate`, `ShipDate`, `ProductKey`, `Region`, `Qty`, `UnitPrice` and `Amount` (`Qty * UnitPrice`). Measures `[Sales Amount] = SUM(Sales[Amount])` and `[Quantity] = SUM(Sales[Qty])`.
- **Product**: Trail Pack and Day Pack (Bags), Rain Shell and Fleece (Jackets), Headlamp (Gear).
- **Date**: every day of 2024 and 2025, with `Year`, `YearMonth` (like `2025-03`), `MonthIndex` and `Quarter`. It's marked as the date table. `Sales[OrderDate]` relates to it (active) and `Sales[ShipDate]` too (inactive).
- **Region**, **Inventory** (month-end stock counts), **Budget** (per category and year, no relationships) and **Security** (which regions each manager sees).

The rows this exercise needs:

| Order | OrderDate | Product | Category | Region | Qty | UnitPrice | Amount |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2024-01-10 | Trail Pack | Bags | East | 2 | 80 | 160 |
| 3 | 2024-02-05 | Day Pack | Bags | East | 3 | 50 | 150 |
| 6 | 2024-03-28 | Trail Pack | Bags | North | 1 | 75 | 75 |
| 8 | 2024-05-09 | Day Pack | Bags | West | 2 | 50 | 100 |
| 10 | 2025-01-08 | Trail Pack | Bags | West | 3 | 80 | 240 |
| 13 | 2025-02-27 | Day Pack | Bags | East | 4 | 45 | 180 |
| 15 | 2025-03-30 | Trail Pack | Bags | East | 1 | 80 | 80 |
| 18 | 2025-06-20 | Day Pack | Bags | North | 2 | 52.50 | 105 |

## Notes

- `SUMX(table, expression)` evaluates the expression once per row of the table, in a row context, and adds the results.
- A weighted average price is total amount over total units: `SUMX(Sales, Qty * UnitPrice) / SUM(Qty)`.
- `AVERAGE(Sales[UnitPrice])` treats every order line the same, whatever its quantity.

### Query 1

```dax
DEFINE
    MEASURE Sales[Avg Price] =
        DIVIDE ( SUMX ( Sales, Sales[Qty] * Sales[UnitPrice] ), SUM ( Sales[Qty] ) )
EVALUATE
SUMMARIZECOLUMNS ( 'Product'[Category], "Avg Price", [Avg Price] )
ORDER BY 'Product'[Category]
```

## Common mistakes

- Averaging unit prices when the business means revenue per unit.
- Multiplying two SUMs: SUM(Qty) * SUM(UnitPrice) isn't revenue.
- Using / instead of DIVIDE where the units can be zero.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can predict an iterator's weighted average and tell it from a simple average.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.

## Sources

- [SUMX](https://learn.microsoft.com/dax/sumx-function-dax)
- [AVERAGE](https://learn.microsoft.com/dax/average-function-dax)
