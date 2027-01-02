# Two fact tables sharing conformed dimensions

Harbor Outfitters added Inventory beside Sales. Someone related Inventory straight to Sales on ProductKey as many-to-many, and now a Date slicer doesn't filter stock, and stock by category is wrong when a product has no sales. Product and Date should serve both facts.

## What you'll do

Relate a second fact table to the same dimension tables as the first, instead of to the first fact, so one slicer filters both.

## What the change set must hold

- No relationship between Inventory and Sales.
- Inventory related to Product and to Date, many-to-one and one way, like Sales.
- Sales keeps its relationships to Product and Date.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## Before you start

- E84

## What this run proves

- Your change set removes the Inventory to Sales relationship and relates both Sales and Inventory to Date and Product many-to-one in a single direction, read from the model definition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- How stock should add up over time. On Hand is a balance, so a measure for it is a separate task.

## Read on Microsoft Learn

- [Many-to-many relationship guidance](https://learn.microsoft.com/power-bi/guidance/relationships-many-to-many)
- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
