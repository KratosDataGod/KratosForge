# Composite model: DirectQuery fact, import dimensions, aggregations

Harbor Outfitters' Sales table has about two billion rows and must stay in the warehouse. Most report visuals show sales by day and product, and they're slow. Someone added a Sales Agg table summed by day and product and mapped its Amount column to Sales, but didn't map Quantity, and left the table in DirectQuery, visible and unrelated.

## What you'll do

Build a composite model in which a large fact stays in DirectQuery, a hidden imported aggregation table with its columns mapped to the fact answers summary queries, and the dimensions it shares are Dual.

## What the change set must hold

- Quantity on Sales Agg mapped to Sales[Quantity] as a sum, like Amount (alternateOf).
- Sales Agg in Import and hidden, so report authors use Sales and the engine picks the aggregation.
- Sales Agg related many-to-one to Date and Product, the dimensions it's summed by.
- Date and Product in Dual, because they relate to both the imported aggregation and the DirectQuery fact.
- Sales and Customer stay DirectQuery.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## Before you start

- E83

## What this run proves

- Your change set maps Sales Agg's Amount and Quantity to Sales[Amount] and Sales[Quantity] as sums, makes Sales Agg Import and hidden and relates it many-to-one to Date and Product, sets Date and Product to Dual, and keeps Sales and Customer DirectQuery, read from the model definition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- Whether a query hits the aggregation. No query runs, so the lab checks the alternateOf mappings in the definition, not which table answers a visual.
- Refresh time and memory use.

## Read on Microsoft Learn

- [User-defined aggregations](https://learn.microsoft.com/power-bi/transform-model/aggregations-advanced)
- [Use composite models in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-composite-models)
- [Manage storage mode in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-storage-mode)
