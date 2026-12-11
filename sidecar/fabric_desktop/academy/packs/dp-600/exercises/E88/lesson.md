# Many-to-many through a bridge table

Harbor Bank's customers can share joint accounts, and one customer can hold several accounts. Transactions belong to accounts. The Customer Account table lists every holder of every account. Relationship managers want transaction totals per customer, and today a customer slicer filters nothing.

## What you'll do

Relate two dimensions that are many-to-many through a bridge table, with one relationship filtering both ways so a customer filter reaches the facts.

## What the change set must hold

- Customer Account related many-to-one to Customer, single direction.
- Customer Account related many-to-one to Account, filtering in both directions, so a filter on Customer continues through Account to Transaction.
- Only that one relationship filters both ways.
- Customer Account hidden from report view.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## Before you start

- E87

## What this run proves

- Your change set relates Customer Account to Customer (one way) and to Account (both ways), keeps Transaction's relationships one way and hides Customer Account, read from the model definition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- The totals a customer slicer would give. A joint account's transactions count for each holder, so customer totals don't add up to the bank total; the lab doesn't run that.

## Read on Microsoft Learn

- [Many-to-many relationship guidance](https://learn.microsoft.com/power-bi/guidance/relationships-many-to-many)
- [Model relationships in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-relationships-understand)
