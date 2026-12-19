# Window functions: WINDOW, OFFSET and INDEX

Harbor Outfitters' planners want, for each month of the first half of 2025, the previous month's sales, a running three-month total and the first month's sales as a baseline, without writing date arithmetic.

## What you'll do

Use OFFSET, WINDOW and INDEX over a sorted relation of months and predict their results, including at the edges.

## The lab model

Harbor Outfitters' lab model has these tables (synthetic, seeded):

- **Sales**: one row per order line, with `OrderDate`, `ShipDate`, `ProductKey`, `Region`, `Qty`, `UnitPrice` and `Amount` (`Qty * UnitPrice`). Measures `[Sales Amount] = SUM(Sales[Amount])` and `[Quantity] = SUM(Sales[Qty])`.
- **Product**: Trail Pack and Day Pack (Bags), Rain Shell and Fleece (Jackets), Headlamp (Gear).
- **Date**: every day of 2024 and 2025, with `Year`, `YearMonth` (like `2025-03`), `MonthIndex` and `Quarter`. It's marked as the date table. `Sales[OrderDate]` relates to it (active) and `Sales[ShipDate]` too (inactive).
- **Region**, **Inventory** (month-end stock counts), **Budget** (per category and year, no relationships) and **Security** (which regions each manager sees).

The rows this exercise needs:

| Month | Sales Amount |
| --- | --- |
| 2025-01 | 360 |
| 2025-02 | 300 |
| 2025-03 | 260 |
| 2025-04 | 165 |
| 2025-05 | 240 |
| 2025-06 | 105 |

## Notes

- `OFFSET(-1, relation, ORDERBY(...))` returns the row one before the current one in the sorted relation.
- `WINDOW(-2, REL, 0, REL, ...)` returns the rows from two before the current row to the current row.
- `INDEX(1, ...)` returns the first row of the sorted relation, whatever the current row is.
- Here the relation is `ALLSELECTED('Date'[YearMonth])`: the six months the query selects. Nothing before 2025-01 is in it.

### Query 1

```dax
DEFINE
    MEASURE Sales[Prev month] =
        CALCULATE ( [Sales Amount], OFFSET ( -1, ALLSELECTED ( 'Date'[YearMonth] ), ORDERBY ( 'Date'[YearMonth] ) ) )
    MEASURE Sales[Last 3 months] =
        CALCULATE ( [Sales Amount], WINDOW ( -2, REL, 0, REL, ALLSELECTED ( 'Date'[YearMonth] ), ORDERBY ( 'Date'[YearMonth] ) ) )
    MEASURE Sales[First month] =
        CALCULATE ( [Sales Amount], INDEX ( 1, ALLSELECTED ( 'Date'[YearMonth] ), ORDERBY ( 'Date'[YearMonth] ) ) )
EVALUATE
SUMMARIZECOLUMNS (
    'Date'[YearMonth],
    TREATAS ( { "2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06" }, 'Date'[YearMonth] ),
    "Sales", [Sales Amount], "Prev", [Prev month], "Last 3", [Last 3 months], "First", [First month]
)
ORDER BY 'Date'[YearMonth]
```

## Common mistakes

- Expecting OFFSET to reach a month outside the relation.
- Forgetting ORDERBY, so 'previous' has no meaning.
- Counting WINDOW's bounds from 1 rather than relative to the current row.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can predict OFFSET, WINDOW and INDEX over a sorted relation, including its edges.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.

## Sources

- [OFFSET](https://learn.microsoft.com/dax/offset-function-dax)
- [WINDOW](https://learn.microsoft.com/dax/window-function-dax)
- [INDEX](https://learn.microsoft.com/dax/index-function-dax)
