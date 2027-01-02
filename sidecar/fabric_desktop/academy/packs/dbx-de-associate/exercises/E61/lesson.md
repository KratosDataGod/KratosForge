# Broken: an analyst with SELECT still can't read the table

The finance team granted SELECT on finance.reporting.revenue to finance_analysts. The analysts still get a permission error. Find the cause, fix it with the narrowest grants and change nothing else.

## What you'll do

Compare what finance_analysts has with what reading a table needs. Fix grants in uc.json and set cause to one of the values in causes.

## What reading a table needs

- USE CATALOG on the catalog.
- USE SCHEMA on the schema.
- SELECT on the table, or on its schema or catalog.

Having only SELECT on a table is not enough to read it. USE CATALOG and USE SCHEMA give no data on their own: they let a principal reach the objects inside.

A privilege granted on a parent applies to all current and future children. So SELECT on the schema would cover payroll too.

## Check and fix in Databricks

```sql
SHOW GRANTS ON TABLE finance.reporting.revenue;

GRANT USE CATALOG ON CATALOG finance TO finance_analysts;
GRANT USE SCHEMA ON SCHEMA finance.reporting TO finance_analysts;
```

A troubleshooting fix changes what was broken and nothing else.

## What this run proves

- Your fix adds USE CATALOG on finance and USE SCHEMA on finance.reporting for finance_analysts, keeps their table-level SELECT, grants nothing broader, leaves data_engineers' grants as they were, and names the cause, as the Unity Catalog privilege docs describe, checked against a model on this PC.

## What it doesn't prove

- That the query then runs, or who is in the group: no Unity Catalog metastore is used here.
- Other reasons a query can fail, such as compute access or a row filter.
