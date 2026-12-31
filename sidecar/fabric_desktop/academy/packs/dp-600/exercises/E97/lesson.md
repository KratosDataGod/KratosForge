# Dynamic ranking with RANKX and RANK

Harbor Outfitters ranks products by 2025 sales for its buying meeting. Two products tie, and the team disagrees whether the next product is fourth or fifth.

## What you'll do

Rank with RANKX over the right table, predict ranks with ties under SKIP and DENSE, and know when RANK fits instead.

## The lab model

Harbor Outfitters' lab model has these tables (synthetic, seeded):

- **Sales**: one row per order line, with `OrderDate`, `ShipDate`, `ProductKey`, `Region`, `Qty`, `UnitPrice` and `Amount` (`Qty * UnitPrice`). Measures `[Sales Amount] = SUM(Sales[Amount])` and `[Quantity] = SUM(Sales[Qty])`.
- **Product**: Trail Pack and Day Pack (Bags), Rain Shell and Fleece (Jackets), Headlamp (Gear).
- **Date**: every day of 2024 and 2025, with `Year`, `YearMonth` (like `2025-03`), `MonthIndex` and `Quarter`. It's marked as the date table. `Sales[OrderDate]` relates to it (active) and `Sales[ShipDate]` too (inactive).
- **Region**, **Inventory** (month-end stock counts), **Budget** (per category and year, no relationships) and **Security** (which regions each manager sees).

The rows this exercise needs:

| Product | Sales 2025 |
| --- | --- |
| Rain Shell | 360 |
| Trail Pack | 320 |
| Fleece | 285 |
| Day Pack | 285 |
| Headlamp | 180 |

## Notes

- `RANKX(ALL('Product'[Product]), [Sales Amount])` ranks the current product among all products, largest first.
- Ties share a rank. With the default `SKIP`, the next rank skips; with `DENSE`, it doesn't.
- `ALL` ranks against every product even when a slicer selects some; `ALLSELECTED` ranks within the selection.
- The newer `RANK` window function ranks rows of a relation sorted with `ORDERBY`, with the same SKIP and DENSE choice.

### Query 1

```dax
DEFINE
    MEASURE Sales[Rank] = RANKX ( ALL ( 'Product'[Product] ), [Sales Amount] )
    MEASURE Sales[Dense rank] = RANKX ( ALL ( 'Product'[Product] ), [Sales Amount], , DESC, DENSE )
EVALUATE
SUMMARIZECOLUMNS (
    'Product'[Product],
    TREATAS ( { 2025 }, 'Date'[Year] ),
    "Sales", [Sales Amount], "Rank", [Rank], "Dense", [Dense rank]
)
ORDER BY [Sales] DESC, 'Product'[Product]
```

## Common mistakes

- Ranking over 'Product' with no ALL, so every row ranks 1 against itself.
- Expecting ranks 1 to 5 with no gaps when there's a tie.
- Using ALL when the report should rank within a slicer selection.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can predict RANKX ranks with ties and choose the table to rank over.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.

## Sources

- [RANKX](https://learn.microsoft.com/dax/rankx-function-dax)
- [RANK](https://learn.microsoft.com/dax/rank-function-dax)
- [ALLSELECTED](https://learn.microsoft.com/dax/allselected-function-dax)
