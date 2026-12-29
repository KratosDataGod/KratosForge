# Time intelligence: YTD, prior year and YoY %

Harbor Outfitters' monthly pack needs sales year to date, the same month last year and the change. The model has a Date table with every day of 2024 and 2025, marked as the date table.

## What you'll do

Write and predict year-to-date, prior-year and year-over-year measures with DAX time intelligence functions.

## The lab model

Harbor Outfitters' lab model has these tables (synthetic, seeded):

- **Sales**: one row per order line, with `OrderDate`, `ShipDate`, `ProductKey`, `Region`, `Qty`, `UnitPrice` and `Amount` (`Qty * UnitPrice`). Measures `[Sales Amount] = SUM(Sales[Amount])` and `[Quantity] = SUM(Sales[Qty])`.
- **Product**: Trail Pack and Day Pack (Bags), Rain Shell and Fleece (Jackets), Headlamp (Gear).
- **Date**: every day of 2024 and 2025, with `Year`, `YearMonth` (like `2025-03`), `MonthIndex` and `Quarter`. It's marked as the date table. `Sales[OrderDate]` relates to it (active) and `Sales[ShipDate]` too (inactive).
- **Region**, **Inventory** (month-end stock counts), **Budget** (per category and year, no relationships) and **Security** (which regions each manager sees).

The rows this exercise needs:

| Month | Sales Amount | Same month 2024 |
| --- | --- | --- |
| 2025-01 | 360 | 280 |
| 2025-02 | 300 | 270 |
| 2025-03 | 260 | 195 |
| 2025-04 | 165 | 220 |
| 2025-05 | 240 | 100 |
| 2025-06 | 105 | 140 |

## Notes

- Time intelligence functions need a date table with one row per day and no gaps, marked as the date table.
- `TOTALYTD([m], 'Date'[Date])` adds the measure from 1 January to the last date in the current context.
- `SAMEPERIODLASTYEAR('Date'[Date])` shifts the dates in context back one year; use it as a CALCULATE filter.
- `DIVIDE(a - b, b)` gives the change as a fraction and returns blank when last year is blank or zero.

### Query 1

```dax
DEFINE
    MEASURE Sales[Sales YTD] = TOTALYTD ( [Sales Amount], 'Date'[Date] )
    MEASURE Sales[Sales PY] = CALCULATE ( [Sales Amount], SAMEPERIODLASTYEAR ( 'Date'[Date] ) )
    MEASURE Sales[YoY %] = DIVIDE ( [Sales Amount] - [Sales PY], [Sales PY] )
EVALUATE
SUMMARIZECOLUMNS (
    'Date'[YearMonth],
    TREATAS ( { "2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06" }, 'Date'[YearMonth] ),
    "Sales", [Sales Amount], "YTD", [Sales YTD], "PY", [Sales PY], "YoY %", [YoY %]
)
ORDER BY 'Date'[YearMonth]
```

## Common mistakes

- Using a date column from the fact table, which has gaps, for time intelligence.
- Dividing by this year instead of last year.
- Forgetting that TOTALYTD restarts every 1 January unless you give a year-end date.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can predict year-to-date, prior-year and year-over-year results.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.

## Sources

- [TOTALYTD](https://learn.microsoft.com/dax/totalytd-function-dax)
- [SAMEPERIODLASTYEAR](https://learn.microsoft.com/dax/sameperiodlastyear-function-dax)
- [Date tables in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-date-tables)
