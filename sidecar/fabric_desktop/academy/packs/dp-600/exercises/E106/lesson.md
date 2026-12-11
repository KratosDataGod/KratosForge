# Field parameters for a measure picker

Harbor Outfitters' category managers want one chart where they choose sales, units or margin from a slicer instead of three charts side by side. Field parameters don't accept implicit measures, and today only Total Sales is an explicit measure.

## What you'll do

Add the explicit measures a field parameter needs and define the field parameter table that lets report readers pick which measure a visual shows.

## What the change set must hold

- Explicit measures Total Units (sum of Quantity) and Margin % (sales minus cost, divided by sales, with DIVIDE).
- A field parameter table, Sales Metric, built from NAMEOF references to Total Sales, Total Units and Margin %, with its order numbers.
- Its three columns: Sales Metric (the name readers see), Sales Metric Fields and Sales Metric Order, the last two hidden.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## Before you start

- E104

## What this run proves

- Your change set adds explicit Total Units and Margin % measures and a Sales Metric table with a visible Sales Metric column and hidden Sales Metric Fields and Sales Metric Order columns, read from the model definition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- The rows of the field parameter table. Its NAMEOF constructor is read as text and not checked, so compare it with the expected answer yourself.
- The slicer and visual on the report page. The ParameterMetadata and groupByColumn lines Power BI Desktop writes are in the reference answer but aren't graded.

## Read on Microsoft Learn

- [Use report readers to change visuals with field parameters](https://learn.microsoft.com/power-bi/create-reports/power-bi-field-parameters)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/analysis-services/tmdl/tmdl-overview)
