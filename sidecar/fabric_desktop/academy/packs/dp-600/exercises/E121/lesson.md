# Incremental refresh policy in TMDL

Harbor Outfitters reloads all of Sales, seven years of order lines, every night, and the refresh now runs close to its time limit. Finance needs five whole years of history. Orders can still change for about ten days after they're placed, and the source stamps every change in ModifiedDate.

## What you'll do

Add the RangeStart and RangeEnd parameters, filter the fact's query with them, and give the table a refresh policy that keeps five years and refreshes the last ten days, refreshing only days that changed.

## What the change set must hold

- Two DateTime parameters, RangeStart and RangeEnd, in the model's expressions.
- Sales filtered with OrderDate >= RangeStart and OrderDate < RangeEnd.
- A refresh policy on Sales: archive 5 years, refresh the last 10 days, in Import mode.
- Detect data changes on ModifiedDate, a different column from the one the data is partitioned by.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## What this run proves

- Your change set adds the RangeStart and RangeEnd expressions and gives Sales a refresh policy that archives 5 years, refreshes 10 days, detects data changes with a polling expression, and is Import mode, read from the model definition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- That the RangeStart and RangeEnd filter folds to the source, or that it uses >= and <. The M is read as text and not graded.
- Partitions the service creates on the first refresh after publishing.

## Read on Microsoft Learn

- [Incremental refresh and real-time data for semantic models](https://learn.microsoft.com/power-bi/connect-data/incremental-refresh-overview)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/analysis-services/tmdl/tmdl-overview)
