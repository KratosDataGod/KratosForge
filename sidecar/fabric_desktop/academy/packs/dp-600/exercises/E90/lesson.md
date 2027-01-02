# Ambiguous filter paths: find and break them

Harbor Outfitters' operations model mixes sales and stock. Power BI Desktop refuses some of its relationships, and where it doesn't, filters behave oddly: a store slicer changes product totals through two routes at once. Sales has an order date and a ship date, both related to Date. Report authors still want sales by ship date.

## What you'll do

Find the relationships that give a filter more than one way between two tables, and break them so each pair of tables has one active path.

## What the change set must hold

- Sales to Date on OrderDateKey stays active; Sales to Date on ShipDateKey stays in the model but inactive.
- A Sales by Ship Date measure that uses the inactive relationship with USERELATIONSHIP.
- Sales to Store and Inventory to Store filter in a single direction.
- No relationship between Inventory and Sales.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## Before you start

- E87

## What this run proves

- Your change set keeps the order date relationship active and the ship date relationship inactive, makes both Store relationships single direction, removes Inventory to Sales, and adds a Sales by Ship Date measure that uses USERELATIONSHIP on ShipDateKey, read from the model definition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- Power BI's own path resolution by priority and weight. The lab checks the relationships you set, not every path between every pair of tables.
- What Sales by Ship Date returns. The measure is read as text.

## Read on Microsoft Learn

- [Model relationships in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-relationships-understand)
- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
