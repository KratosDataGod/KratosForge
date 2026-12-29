# Inactive relationship and USERELATIONSHIP for ship date

Harbor Outfitters' warehouse team counts sales in the month an order ships, finance in the month it's ordered. The model has one Date table with an active relationship on OrderDate and an inactive one on ShipDate.

## What you'll do

Use USERELATIONSHIP to report on an inactive relationship and predict how the results differ from the active one.

## The lab model

Harbor Outfitters' lab model has these tables (synthetic, seeded):

- **Sales**: one row per order line, with `OrderDate`, `ShipDate`, `ProductKey`, `Region`, `Qty`, `UnitPrice` and `Amount` (`Qty * UnitPrice`). Measures `[Sales Amount] = SUM(Sales[Amount])` and `[Quantity] = SUM(Sales[Qty])`.
- **Product**: Trail Pack and Day Pack (Bags), Rain Shell and Fleece (Jackets), Headlamp (Gear).
- **Date**: every day of 2024 and 2025, with `Year`, `YearMonth` (like `2025-03`), `MonthIndex` and `Quarter`. It's marked as the date table. `Sales[OrderDate]` relates to it (active) and `Sales[ShipDate]` too (inactive).
- **Region**, **Inventory** (month-end stock counts), **Budget** (per category and year, no relationships) and **Security** (which regions each manager sees).

The rows this exercise needs:

| Order | OrderDate | ShipDate | Product | Category | Region | Qty | UnitPrice | Amount |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2024-01-10 | 2024-01-12 | Trail Pack | Bags | East | 2 | 80 | 160 |
| 2 | 2024-01-20 | 2024-02-02 | Rain Shell | Jackets | West | 1 | 120 | 120 |
| 3 | 2024-02-05 | 2024-02-07 | Day Pack | Bags | East | 3 | 50 | 150 |
| 4 | 2024-02-18 | 2024-02-20 | Headlamp | Gear | North | 4 | 30 | 120 |
| 5 | 2024-03-03 | 2024-03-05 | Fleece | Jackets | West | 2 | 60 | 120 |
| 6 | 2024-03-28 | 2024-04-03 | Trail Pack | Bags | North | 1 | 75 | 75 |

## Notes

- A model can hold more than one relationship between two tables, but only one is active.
- `USERELATIONSHIP(Sales[ShipDate], 'Date'[Date])` inside CALCULATE uses the inactive relationship for that calculation; the active one is ignored there.
- The relationship has to exist in the model; USERELATIONSHIP can't create one.

### Query 1

```dax
EVALUATE
SUMMARIZECOLUMNS (
    'Date'[YearMonth],
    TREATAS ( { "2024-01", "2024-02" }, 'Date'[YearMonth] ),
    "By order date", [Sales Amount],
    "By ship date", CALCULATE ( [Sales Amount], USERELATIONSHIP ( Sales[ShipDate], 'Date'[Date] ) )
)
ORDER BY 'Date'[YearMonth]
```

## Common mistakes

- Expecting USERELATIONSHIP to work without the inactive relationship in the model.
- Using it outside CALCULATE.
- Making both relationships active, which the model doesn't allow.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can predict results over an inactive relationship turned on with USERELATIONSHIP.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.

## Sources

- [USERELATIONSHIP](https://learn.microsoft.com/dax/userelationship-function-dax)
- [Active versus inactive relationship guidance](https://learn.microsoft.com/power-bi/guidance/relationships-active-inactive)
