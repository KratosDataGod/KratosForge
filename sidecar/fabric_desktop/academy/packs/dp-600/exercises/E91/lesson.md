# Many-to-many cardinality versus a bridge: trade-offs

Harbor Outfitters' Finance team sets sales targets per product category and month, not per product and day. Someone proposed building a category bridge table between Product and Target. The analysts want targets beside sales by category and month, and they don't want a target repeated on every product row.

## What you'll do

Relate a fact stored at a higher grain than its dimensions: a many-to-many relationship on a non-key attribute, a one-to-many relationship on the first day of the period, and a measure that hides totals below the target's grain.

## What the change set must hold

- Target related to Product on Category as many-to-many, filtering one way, from Product to Target.
- Target related to Date on MonthStart (the first day of each month) many-to-one.
- No bridge table: a many-to-many relationship on the attribute is enough here.
- A Target Amount measure that returns blank when a single product or a single day is filtered, and TargetAmount hidden.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## Before you start

- E88

## What this run proves

- Your change set relates Target to Product on Category many-to-many with a single-direction filter and to Date on MonthStart many-to-one, adds no bridge table, hides TargetAmount and adds a Target Amount measure that uses ISFILTERED with SUM ( Target[TargetAmount] ), read from the model definition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- Which way the single-direction filter flows. The lab reads that the relationship filters one way, not its direction.
- That Target Amount returns blank at product or day level. The measure is read as text.

## Read on Microsoft Learn

- [Many-to-many relationship guidance](https://learn.microsoft.com/power-bi/guidance/relationships-many-to-many)
- [Model relationships in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-relationships-understand)
