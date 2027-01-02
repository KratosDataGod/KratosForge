# Best-practice rules on a model, then fix the findings

Before Harbor Outfitters certifies its sales model, it must pass the team's best-practice rules. Run reports findings: a key whose type differs between Sales and Product, a text key, a floating-point amount, a visible foreign key, a table with no description and a column name with a trailing space.

## What you'll do

Run model best-practice rules on a semantic model definition and fix every finding without removing the relationships the rules point at.

## What the change set must hold

- Sales[ProductKey] a whole number, like Product[ProductKey].
- Sales[Amount] decimal, not double.
- Sales[CustomerKey] hidden.
- Customer described, and its Segment column named without the trailing space.
- Every relationship kept, so the rules pass because the model is right, not because the relationships are gone.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## Before you start

- E84
- E124

## What this run proves

- Your change set leaves rules SM001, SM002, SM003, SM004, SM005 and SM007 with no findings while keeping Sales' relationships to Date, Product and Customer and a Customer[Segment] column, read from the model definition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- Rules that need data or the service, such as SM006, which needs to know which tables are facts.
- Every rule in other best-practice rule sets, such as those in external tools.

## Read on Microsoft Learn

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
- [Data reduction techniques for Import modeling](https://learn.microsoft.com/power-bi/guidance/import-modeling-data-reduction)
- [Model relationships in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-relationships-understand)
