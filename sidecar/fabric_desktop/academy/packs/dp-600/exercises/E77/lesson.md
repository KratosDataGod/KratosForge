# DAX query: DEFINE MEASURE to test a measure

Before adding an Avg Order Value measure to the shared model, Harbor Outfitters' BI lead wants it tested in a DAX query, by region and overall, so a mistake never reaches the published model.

## What you'll do

Use DEFINE MEASURE in a DAX query to try a measure, predict its results, and know what the definition does to the model.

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
| 2 | 2024-01-20 | Rain Shell | Jackets | West | 1 | 120 | 120 |
| 3 | 2024-02-05 | Day Pack | Bags | East | 3 | 50 | 150 |
| 4 | 2024-02-18 | Headlamp | Gear | North | 4 | 30 | 120 |
| 5 | 2024-03-03 | Fleece | Jackets | West | 2 | 60 | 120 |
| 6 | 2024-03-28 | Trail Pack | Bags | North | 1 | 75 | 75 |
| 7 | 2024-04-11 | Rain Shell | Jackets | East | 2 | 110 | 220 |
| 8 | 2024-05-09 | Day Pack | Bags | West | 2 | 50 | 100 |
| 9 | 2024-06-15 | Headlamp | Gear | East | 5 | 28 | 140 |
| 10 | 2025-01-08 | Trail Pack | Bags | West | 3 | 80 | 240 |
| 11 | 2025-01-25 | Fleece | Jackets | East | 2 | 60 | 120 |
| 12 | 2025-02-14 | Rain Shell | Jackets | North | 1 | 120 | 120 |
| 13 | 2025-02-27 | Day Pack | Bags | East | 4 | 45 | 180 |
| 14 | 2025-03-10 | Headlamp | Gear | West | 6 | 30 | 180 |
| 15 | 2025-03-30 | Trail Pack | Bags | East | 1 | 80 | 80 |
| 16 | 2025-04-16 | Fleece | Jackets | North | 3 | 55 | 165 |
| 17 | 2025-05-05 | Rain Shell | Jackets | West | 2 | 120 | 240 |
| 18 | 2025-06-20 | Day Pack | Bags | North | 2 | 52.50 | 105 |

## Notes

- `DEFINE MEASURE Table[Name] = ...` creates a measure for that query only. The model doesn't change.
- In DAX query view, Power BI Desktop offers to add a query's defined measure to the model; until you accept, it stays in the query.
- `ROW` returns a one-row table, handy for checking a measure with no grouping.
- Each order here has one line, so `DISTINCTCOUNT(Sales[OrderID])` counts the orders in the current filter.

### Query 1

```dax
DEFINE
    MEASURE Sales[Avg Order Value] =
        DIVIDE ( [Sales Amount], DISTINCTCOUNT ( Sales[OrderID] ) )
EVALUATE
SUMMARIZECOLUMNS ( 'Region'[Region], "AOV", [Avg Order Value] )
ORDER BY 'Region'[Region]
```

### Query 2

```dax
DEFINE
    MEASURE Sales[Avg Order Value] =
        DIVIDE ( [Sales Amount], DISTINCTCOUNT ( Sales[OrderID] ) )
EVALUATE
ROW ( "AOV", [Avg Order Value] )
```

## Common mistakes

- Expecting a DEFINE MEASURE to be saved in the model.
- Averaging the regions' averages to get the overall value.
- Using AVERAGE(Sales[Amount]) when the business asked for amount per order.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can predict a query-defined measure's results and know it doesn't change the model.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.

## Sources

- [DAX queries](https://learn.microsoft.com/dax/dax-queries)
- [DAX query view](https://learn.microsoft.com/power-bi/transform-model/dax-query-view)
