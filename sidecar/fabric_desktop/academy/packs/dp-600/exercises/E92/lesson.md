# Variables that remove repeated work

Harbor Outfitters' growth measure repeated the prior-year CALCULATE three times and nobody could read it. The BI lead asks for it rewritten with variables, and for everyone to understand when a variable is evaluated.

## What you'll do

Rewrite a measure with VAR and RETURN, predict its result, and explain why a variable doesn't change inside a later CALCULATE.

## The lab model

Harbor Outfitters' lab model has these tables (synthetic, seeded):

- **Sales**: one row per order line, with `OrderDate`, `ShipDate`, `ProductKey`, `Region`, `Qty`, `UnitPrice` and `Amount` (`Qty * UnitPrice`). Measures `[Sales Amount] = SUM(Sales[Amount])` and `[Quantity] = SUM(Sales[Qty])`.
- **Product**: Trail Pack and Day Pack (Bags), Rain Shell and Fleece (Jackets), Headlamp (Gear).
- **Date**: every day of 2024 and 2025, with `Year`, `YearMonth` (like `2025-03`), `MonthIndex` and `Quarter`. It's marked as the date table. `Sales[OrderDate]` relates to it (active) and `Sales[ShipDate]` too (inactive).
- **Region**, **Inventory** (month-end stock counts), **Budget** (per category and year, no relationships) and **Security** (which regions each manager sees).

The rows this exercise needs:

Sales Amount by year: 2024 1,205, 2025 1,430.

## Notes

- `VAR name = expression` evaluates the expression once, in the filter context where the variable is defined.
- `RETURN` gives the result. Variables make a measure easier to read and debug and avoid evaluating the same expression twice.
- A variable is a constant afterwards: CALCULATE can't change its value, because it has already been evaluated.

### Measure 1

```dax
Sales Growth % =
VAR ThisYear = [Sales Amount]
VAR LastYear = CALCULATE ( [Sales Amount], SAMEPERIODLASTYEAR ( 'Date'[Date] ) )
RETURN
    DIVIDE ( ThisYear - LastYear, LastYear )
```

### Measure 2

```dax
Trap =
VAR ThisYear = [Sales Amount]
RETURN
    CALCULATE ( ThisYear, 'Date'[Year] = 2024 )
```

## Common mistakes

- Expecting CALCULATE to re-evaluate a variable under a new filter.
- Repeating the same CALCULATE several times instead of storing it once.
- Dividing with / instead of DIVIDE, which errors or gives infinity when last year is zero.

## How it runs here

This is a knowledge check. You predict what each DAX query or measure returns; your answers are scored against the key on this PC. Nothing runs: KratosForge never evaluates DAX itself. The answers were worked out by hand from the seeded rows above.

When the Power BI Desktop lab (dax_lab) is ready, this exercise also gets a graded version: you write the DAX in a small lab model, Power BI Desktop's own engine runs it on your PC, and the result rows are compared with the expected rows.

## What this run proves

- KNOWLEDGE ONLY: you can predict a measure with variables and know when a variable is evaluated.

## What it doesn't prove

- That your own DAX runs and returns these rows: nothing runs here. A graded lab in Power BI Desktop's engine (dax_lab) comes later.

## Sources

- [Use variables to improve your DAX formulas](https://learn.microsoft.com/power-bi/guidance/dax-variables)
- [VAR](https://learn.microsoft.com/dax/var-dax)
- [SAMEPERIODLASTYEAR](https://learn.microsoft.com/dax/sameperiodlastyear-function-dax)
