# Cardinality and cross-filter direction

Harbor Outfitters' model was built quickly. Product is related to Sales as many-to-many even though ProductKey is unique in Product, so RELATED can't reach product columns and visuals join with inner-join behaviour. Sales filters Customer in both directions for no reason anyone remembers, and the customer slicer has slowed down.

## What you'll do

Set each relationship's cardinality from whether its columns hold unique values, and keep filters flowing one way unless a scenario needs both.

## What the change set must hold

- Sales to Product many-to-one: ProductKey is unique in Product.
- Sales to Customer filtering in a single direction.
- Sales to Date left as it is: many-to-one, single direction, active.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## Before you start

- E84

## What this run proves

- Your change set makes Sales to Product and Sales to Customer many-to-one with single-direction filters and leaves Sales to Date many-to-one, single direction and active, read from the model definition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- That ProductKey and CustomerKey really are unique in their tables. No data is loaded.

## Read on Microsoft Learn

- [Model relationships in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-relationships-understand)
