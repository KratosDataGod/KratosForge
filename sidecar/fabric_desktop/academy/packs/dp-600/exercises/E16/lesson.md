# Save as .pbip, then change a measure in TMDL

Harbor Outfitters saved its sales report as a Power BI project so the model can live in Git. Finance now wants Total Sales to mean sales after discount, shown with two decimals. You'll make the change in the TMDL file, the way a reviewer would see it in a pull request.

## What you'll do

Change a measure in a Power BI project's TMDL files by hand, so the project still opens and the measure has its new expression, format and description.

## What the change set must hold

- Total Sales returns the amount after discount: Sales[Amount] minus Sales[Discount].
- Its format string is #,0.00 and its description says what it now returns.
- The change goes in the Sales table's own file, so the project still has one definition folder and still opens.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## What this run proves

- Your change set leaves one definition folder that reads cleanly, keeps every reference in the project resolving, keeps the Sales columns, and gives Total Sales an expression that uses the Amount and Discount columns with format #,0.00 and a description, read on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- That the new expression gives the right totals. It's read as text, so the lab checks that it uses both Amount and Discount; SUM ( Sales[Amount] ) - SUM ( Sales[Discount] ) passes too and is also right.
- Saving as .pbip from Power BI Desktop, and the report pages.

## Read on Microsoft Learn

- [Power BI Desktop projects (PBIP)](https://learn.microsoft.com/power-bi/developer/projects/projects-overview)
- [Power BI Desktop project semantic model folder](https://learn.microsoft.com/power-bi/developer/projects/projects-dataset)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/analysis-services/tmdl/tmdl-overview)
