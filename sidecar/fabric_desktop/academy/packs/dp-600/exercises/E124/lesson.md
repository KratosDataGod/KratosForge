# Document the model: descriptions, display folders, hierarchies, perspectives

Harbor Outfitters is opening its sales model to every store manager for self-service reports. Today nothing has a description, the measures sit in one long list, managers drill from year to day by hand, and they're overwhelmed by fields they never use.

## What you'll do

Make a model easy to build on: describe every table, visible column and measure, group measures in display folders, add a date hierarchy and a perspective for one audience.

## What the change set must hold

- A description on every table, every visible column and every measure.
- Total Sales and Average Price in a Revenue display folder; Total Units in a Volume folder.
- A Calendar hierarchy on Date: Year, then Month, then Date.
- A Store Managers perspective with Total Sales, Total Units, the Store and Region columns and the Calendar hierarchy.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## Before you start

- E84

## What this run proves

- Your change set describes every table, visible column and measure, puts Total Sales and Average Price in Revenue and Total Units in Volume, adds a Calendar hierarchy on Date with levels Year, Month and Date in that order, and adds a Store Managers perspective that shows Total Sales, Total Units, Store, Region and Calendar, read from the model definition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- What else the perspective shows. The lab checks that the fields managers need are in it, not that everything else is left out, so compare it with the expected answer yourself.
- Whether the descriptions are useful. Any text counts.

## Read on Microsoft Learn

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
- [Hierarchies in tabular models](https://learn.microsoft.com/analysis-services/tabular-models/hierarchies-ssas-tabular)
- [Perspectives in tabular models](https://learn.microsoft.com/analysis-services/tabular-models/perspectives-ssas-tabular)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/analysis-services/tmdl/tmdl-overview)
