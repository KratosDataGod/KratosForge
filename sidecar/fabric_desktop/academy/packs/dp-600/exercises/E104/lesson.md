# Calculation group for time intelligence

Harbor Outfitters' model has Total Sales and Total Units, and Finance keeps asking for YTD, prior year and growth versions of each. Writing four measures per base measure won't last. Discourage implicit measures is already on, because calculation items apply only to explicit measures.

## What you'll do

Write a calculation group whose items apply year-to-date, prior year and year-over-year logic to any measure, in a set order and with a percentage format for the growth item.

## What the change set must hold

- A calculation group table, Time Intelligence, with a Time Calculation column sorted by a hidden Ordinal column.
- Items in this order: Current (the measure itself), YTD (with DATESYTD), PY (with SAMEPERIODLASTYEAR) and YOY % (growth over the prior year, with DIVIDE).
- YOY % shows as a percentage through its own format string expression.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## What this run proves

- Your change set adds a Time Intelligence calculation group with items Current, YTD, PY and YOY % in that order, YTD using DATESYTD, PY using SAMEPERIODLASTYEAR, YOY % using DIVIDE with a format string expression, and a visible Time Calculation column with a hidden Ordinal, read from the model definition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- The numbers each item gives. The DAX is read as text; no measure is evaluated.
- That Date is a proper date table, which time intelligence functions need. The starter model already marks it.

## Read on Microsoft Learn

- [Create calculation groups](https://learn.microsoft.com/power-bi/transform-model/calculation-groups)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/analysis-services/tmdl/tmdl-overview)
