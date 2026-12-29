# DAX query: EVALUATE SUMMARIZECOLUMNS

Harbor Outfitters' analysts want a quick table of sales by category and year without building a visual. The BI lead asks them to write it as a DAX query in DAX query view, so it can be kept in the project and rerun.

## What you'll do

Read and predict the result of a DAX query that groups with SUMMARIZECOLUMNS, filters with TREATAS and sorts with ORDER BY.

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

- A DAX query starts with `EVALUATE` and returns a table. `ORDER BY` sorts it; without it the order isn't guaranteed.
- `SUMMARIZECOLUMNS` groups by the columns you list and adds a column for each named expression.
- A filter argument such as `TREATAS({2025}, 'Date'[Year])` filters the whole result without becoming a column.
- `SUMMARIZECOLUMNS` leaves out a group when every expression is blank for it.

### Query 1

```dax
EVALUATE
SUMMARIZECOLUMNS (
    'Product'[Category],
    'Date'[Year],
    "Sales", [Sales Amount]
)
ORDER BY 'Product'[Category], 'Date'[Year]
```

### Query 2

```dax
EVALUATE
SUMMARIZECOLUMNS (
    'Product'[Category],
    TREATAS ( { 2025 }, 'Date'[Year] ),
    TREATAS ( { "North" }, 'Region'[Region] ),
    "Sales", [Sales Amount]
)
ORDER BY 'Product'[Category]
```

## Common mistakes

- Expecting a row for every category even when its measure is blank.
- Expecting the rows in a set order without ORDER BY.
- Listing a filter column as a group-by column when you only wanted it to filter.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can predict the rows a SUMMARIZECOLUMNS query returns, including the groups it drops.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.

## Sources

- [SUMMARIZECOLUMNS](https://learn.microsoft.com/dax/summarizecolumns-function-dax)
- [DAX queries](https://learn.microsoft.com/dax/dax-queries)
- [TREATAS](https://learn.microsoft.com/dax/treatas-function-dax)
