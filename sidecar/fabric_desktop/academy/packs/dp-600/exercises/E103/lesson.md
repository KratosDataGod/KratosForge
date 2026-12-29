# Rolling three-month average with DATESINPERIOD

Harbor Outfitters' sales jump around month to month, so planners want a smoothed line: the average of the last three months, ending with the month on each row.

## What you'll do

Build a rolling window with DATESINPERIOD and predict it, including months whose window reaches before the first sale.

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

There were no sales in November or December 2024.

## Notes

- `DATESINPERIOD('Date'[Date], MAX('Date'[Date]), -3, MONTH)` returns the dates in the three months ending on the last date in context.
- Used as a CALCULATE filter on the marked date table, it replaces the row's month filter with that window.
- Dividing by 3 treats months with no sales as zero. `AVERAGEX` over months would skip them instead: decide which the business means.
- The window doesn't care whether the earlier months are inside the query's month list: it filters dates, not the visual's rows.

### Query 1

```dax
DEFINE
    MEASURE Sales[Rolling 3 months] =
        CALCULATE ( [Sales Amount], DATESINPERIOD ( 'Date'[Date], MAX ( 'Date'[Date] ), -3, MONTH ) )
    MEASURE Sales[Rolling 3-month avg] = DIVIDE ( [Rolling 3 months], 3 )
EVALUATE
SUMMARIZECOLUMNS (
    'Date'[YearMonth],
    TREATAS ( { "2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06" }, 'Date'[YearMonth] ),
    "Sales", [Sales Amount], "Rolling", [Rolling 3 months], "Avg", [Rolling 3-month avg]
)
ORDER BY 'Date'[YearMonth]
```

## Common mistakes

- Using MIN('Date'[Date]) as the end, which shifts the window a month back.
- Expecting the window to stop at the first selected month.
- Using DATESYTD, which restarts each January.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can predict a rolling three-month total and average built with DATESINPERIOD.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.

## Sources

- [DATESINPERIOD](https://learn.microsoft.com/dax/datesinperiod-function-dax)
- [Date tables in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-date-tables)
