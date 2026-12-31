# Calculation groups: which item applies first

Harbor Outfitters' model has two calculation groups. Freight (precedence 100) has an item that adds a flat 100 of freight; Tax (precedence 200) has an item that adds 25% tax. Finance asks whether tax is charged on the freight when a report picks both.

## What you'll do

Predict how two calculation groups combine on one measure, using precedence, and say what SELECTEDMEASURE refers to.

## The lab model

Harbor Outfitters' lab model has these tables (synthetic, seeded):

- **Sales**: one row per order line, with `OrderDate`, `ShipDate`, `ProductKey`, `Region`, `Qty`, `UnitPrice` and `Amount` (`Qty * UnitPrice`). Measures `[Sales Amount] = SUM(Sales[Amount])` and `[Quantity] = SUM(Sales[Qty])`.
- **Product**: Trail Pack and Day Pack (Bags), Rain Shell and Fleece (Jackets), Headlamp (Gear).
- **Date**: every day of 2024 and 2025, with `Year`, `YearMonth` (like `2025-03`), `MonthIndex` and `Quarter`. It's marked as the date table. `Sales[OrderDate]` relates to it (active) and `Sales[ShipDate]` too (inactive).
- **Region**, **Inventory** (month-end stock counts), **Budget** (per category and year, no relationships) and **Security** (which regions each manager sees).

The rows this exercise needs:

Sales Amount for 2025-01: 360.

| Calculation group | Precedence | Item | Expression |
| --- | --- | --- | --- |
| Freight | 100 | Add freight | `SELECTEDMEASURE() + 100` |
| Tax | 200 | With tax | `SELECTEDMEASURE() * 1.25` |

## Notes

- A calculation item replaces the measure in context with its expression; `SELECTEDMEASURE()` stands for that measure.
- When items from two groups apply, the group with the higher precedence is applied first and becomes the outer expression; the lower-precedence item is evaluated inside it.
- So with Tax at 200 and Freight at 100, the result is `(Sales Amount + 100) * 1.25`.
- Calculation groups need implicit measures discouraged: they only apply to explicit measures.

### Query 1

```dax
EVALUATE
SUMMARIZECOLUMNS (
    'Date'[YearMonth],
    TREATAS ( { "2025-01" }, 'Date'[YearMonth] ),
    TREATAS ( { "Add freight" }, 'Freight'[Freight option] ),
    TREATAS ( { "With tax" }, 'Tax'[Tax option] ),
    "Sales", [Sales Amount]
)
```

## Common mistakes

- Assuming the order follows the slicers or the query's filter order.
- Assuming lower precedence means applied first and outermost.
- Expecting calculation items to change implicit measures.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can predict how calculation items from two groups combine by precedence.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.

## Sources

- [Calculation groups](https://learn.microsoft.com/analysis-services/tabular-models/calculation-groups)
- [SELECTEDMEASURE](https://learn.microsoft.com/dax/selectedmeasure-function-dax)
