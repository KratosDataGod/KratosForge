# Storage mode per table for four scenarios

Harbor Outfitters' e-commerce model has four tables, all imported today. Web Events gets about 40 million rows a day from a SQL database, and the web team needs to see events from the last few minutes. Sales Target comes from Finance's Excel workbook each month. Region Lookup is eight rows that change once a year. Product is shared: it filters both Web Events and Sales Target.

## What you'll do

Choose Import, DirectQuery or Dual for each table from what the business needs of it, and set it in the table's partition.

## What the change set must hold

- Web Events in DirectQuery, so visuals read the source when they load.
- Sales Target and Region Lookup stay Import.
- Product in Dual, so it can act as Import with the imported target and as DirectQuery with the live events.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## What this run proves

- Your change set gives Web Events DirectQuery, Product Dual, and keeps Sales Target and Region Lookup Import, read from each table's partition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- How fast visuals load or how much memory the model uses. Nothing is queried.
- That the source supports DirectQuery; the lab takes Web Events' SQL source as one that does.

## Read on Microsoft Learn

- [Manage storage mode in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-storage-mode)
- [Use composite models in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-composite-models)
