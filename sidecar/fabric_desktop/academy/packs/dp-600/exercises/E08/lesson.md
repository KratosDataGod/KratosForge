# Column-level security in a warehouse with GRANT on a column list

RetailDW's dbo.Customers feeds both T-SQL users and a Direct Lake semantic model. Marketing sizes campaigns, support agents call customers back and the credit team reviews limits. Personal contact details and credit limits must reach only the people who need them, from every tool they use.

## What you'll do

Plan GRANT SELECT on a column list so each of three roles reads only the customer columns its work needs, and predict how a SELECT * and a Direct Lake semantic model behave under column-level security.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the situation and the settings you choose. Check my work reads it as data against rules taken from the Microsoft Learn pages below; Run lists every setting so you can see what the checks read. Nothing is set in any workspace.

## What this run proves

- Simulation of service behaviour: each role's column list is exactly the columns its work needs, the full-table grant goes only where every column is needed, and your answers on SELECT * and Direct Lake follow the warehouse column-level security page, checked against a model on this PC.

## What it doesn't prove

- That any GRANT runs: no T-SQL is executed against a warehouse here.
- The exact error text, which the model doesn't reproduce.
- Row-level security, dynamic data masking and access through OneLake or Spark, which column-level security doesn't cover.
- Workspace Admin, Member and Contributor roles, which the scenario leaves out (members have only item Read).

## Sources

- [Column-level security in Fabric data warehousing](https://learn.microsoft.com/en-us/fabric/data-warehouse/column-level-security)
- [SQL granular permissions](https://learn.microsoft.com/en-us/fabric/data-warehouse/sql-granular-permissions)
