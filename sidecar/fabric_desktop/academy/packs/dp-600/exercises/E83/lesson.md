# Dual mode on dimensions in a composite model

Harbor Outfitters' sales model is all DirectQuery. The planners added Forecast as an Import table, and now visuals that slice forecast against sales by date or customer are slow and some relationships show as limited. Promotion only ever filters Sales.

## What you'll do

Set the smallest set of dimension tables to Dual in a composite model, so relationships to both the Import and the DirectQuery fact stay regular.

## What the change set must hold

- Date and Customer in Dual: each filters both Sales and Forecast.
- Promotion stays DirectQuery: it filters only the DirectQuery Sales table.
- Sales stays DirectQuery and Forecast stays Import.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## Before you start

- E82

## What this run proves

- Your change set sets Date and Customer to Dual and leaves Promotion and Sales DirectQuery and Forecast Import, read from each table's partition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- Whether a given query uses the cache or the source. Nothing is queried.
- That every table comes from the same source, which Dual needs; the lab takes Sales' SQL source to hold all the DirectQuery tables.

## Read on Microsoft Learn

- [Manage storage mode in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-storage-mode)
- [Use composite models in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-composite-models)
