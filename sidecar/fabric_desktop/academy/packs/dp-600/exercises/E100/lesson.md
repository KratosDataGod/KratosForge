# Semi-additive measures: closing stock

Harbor Outfitters counts stock at each month end. The quarterly report shows "closing stock" for Q1 2025, and three people have written three different measures that disagree. The Rain Shell count for 31 March was never taken.

## What you'll do

Write a closing balance that doesn't add up over time, and predict how LASTDATE and LASTNONBLANK handle a missing count.

## The lab model

Harbor Outfitters' lab model has these tables (synthetic, seeded):

- **Sales**: one row per order line, with `OrderDate`, `ShipDate`, `ProductKey`, `Region`, `Qty`, `UnitPrice` and `Amount` (`Qty * UnitPrice`). Measures `[Sales Amount] = SUM(Sales[Amount])` and `[Quantity] = SUM(Sales[Qty])`.
- **Product**: Trail Pack and Day Pack (Bags), Rain Shell and Fleece (Jackets), Headlamp (Gear).
- **Date**: every day of 2024 and 2025, with `Year`, `YearMonth` (like `2025-03`), `MonthIndex` and `Quarter`. It's marked as the date table. `Sales[OrderDate]` relates to it (active) and `Sales[ShipDate]` too (inactive).
- **Region**, **Inventory** (month-end stock counts), **Budget** (per category and year, no relationships) and **Security** (which regions each manager sees).

The rows this exercise needs:

| SnapshotDate | Product | OnHand |
| --- | --- | --- |
| 2025-01-31 | Trail Pack | 40 |
| 2025-02-28 | Trail Pack | 35 |
| 2025-03-31 | Trail Pack | 50 |
| 2025-01-31 | Rain Shell | 20 |
| 2025-02-28 | Rain Shell | 25 |

## Notes

- Stock is semi-additive: you can add it across products, but not across dates. Q1's stock isn't January's plus February's plus March's.
- `LASTDATE('Date'[Date])` is the last date in the current context: 31 March for Q1, whether or not anything was counted then.
- `LASTNONBLANK('Date'[Date], expr)` is the last date where the expression isn't blank. Over all products, that's the last date anything was counted.
- Iterating products with `SUMX(VALUES(...))` and taking each product's own last count handles a product whose count is missing.

### Query 1

```dax
DEFINE
    MEASURE Inventory[Units summed] = SUM ( Inventory[OnHand] )
    MEASURE Inventory[Closing (LASTDATE)] = CALCULATE ( SUM ( Inventory[OnHand] ), LASTDATE ( 'Date'[Date] ) )
    MEASURE Inventory[Closing (last count)] =
        CALCULATE ( SUM ( Inventory[OnHand] ), LASTNONBLANK ( 'Date'[Date], CALCULATE ( SUM ( Inventory[OnHand] ) ) ) )
    MEASURE Inventory[Closing by product] = SUMX ( VALUES ( 'Product'[Product] ), [Closing (last count)] )
EVALUATE
SUMMARIZECOLUMNS (
    TREATAS ( { 2025 }, 'Date'[Year] ),
    TREATAS ( { "Q1" }, 'Date'[Quarter] ),
    "Summed", [Units summed], "LASTDATE", [Closing (LASTDATE)],
    "Last count", [Closing (last count)], "By product", [Closing by product]
)
```

## Common mistakes

- Summing snapshots over a quarter.
- Using LASTDATE and losing every product not counted on the last day.
- Assuming LASTNONBLANK over all products finds each product's own last count.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can predict semi-additive closing-balance measures, including a missing count.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.

## Sources

- [LASTNONBLANK](https://learn.microsoft.com/dax/lastnonblank-function-dax)
- [LASTDATE](https://learn.microsoft.com/dax/lastdate-function-dax)
- [CLOSINGBALANCEQUARTER](https://learn.microsoft.com/dax/closingbalancequarter-function-dax)
