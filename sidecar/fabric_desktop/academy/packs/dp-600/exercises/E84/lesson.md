# Build a star model in TMDL: relationships, hidden keys, date table

Harbor Outfitters loaded Sales, Product, Customer and Date into a new model, but nothing is related yet, so a sales visual sliced by category shows the same total on every row. The Date table is already marked as a date table.

## What you'll do

Relate a fact table to its dimension tables one-to-many with single-direction filters, and hide the keys report authors don't need.

## What the change set must hold

- Sales relates to Date, Product and Customer on DateKey, ProductKey and CustomerKey: many-to-one from Sales, filtering one way, active.
- The keys on Sales are hidden; the dimensions' descriptive columns stay visible.
- The model passes the relationship best-practice rules: matching key types, integer keys and hidden foreign keys.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## What this run proves

- Your change set relates Sales to Date, Product and Customer many-to-one with single-direction, active relationships, hides the Sales keys and passes rules SM001, SM002 and SM004, read from the model definition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- That the keys match row for row. No data is loaded, so orphan keys aren't found.

## Read on Microsoft Learn

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
- [Model relationships in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-relationships-understand)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/analysis-services/tmdl/tmdl-overview)
