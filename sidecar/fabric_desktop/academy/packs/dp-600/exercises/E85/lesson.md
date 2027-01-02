# Turn a flat, wide model into a star

Harbor Outfitters' first model was one table, Sales Flat, with the product name, category and colour repeated on every order line. Report authors can't build a product slicer that also filters the new returns data, and the table keeps growing. You'll reshape it into a star.

## What you'll do

Split a wide table that mixes facts and product attributes into a fact table and a product dimension related one-to-many.

## What the change set must hold

- A Product dimension with ProductKey (hidden), Product, Category and Colour.
- A Sales fact with OrderLine, DateKey, ProductKey, Quantity and Amount, and no product attributes.
- Sales related to Product and to Date, many-to-one and one way.
- Sales Flat removed from the model.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## Before you start

- E84

## What this run proves

- Your change set adds a Product dimension holding the product attributes, a Sales fact without them, many-to-one single-direction relationships from Sales to Product and Date, hides the product keys and removes Sales Flat, read from the model definition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- The Power Query steps that would build Product from the source. The partitions' M is read as text, and Product's query here is a placeholder.
- That every ProductKey in Sales has a Product row.

## Read on Microsoft Learn

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
- [Model relationships in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-relationships-understand)
