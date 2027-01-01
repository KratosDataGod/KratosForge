# Broken: a wide sales table that loses some sales and repeats others

The store report reads gold_sales_wide, one row per sale. Its row count matches sales, so the job was trusted, but the report's revenue is 140.00 and the till says 120.00. The report shows 'Unknown product' and 'Uncategorized' when a name is missing, and a store's current name. The job is the SQL in your workspace.

## What you'll do

Diagnose why a denormalized table has the right number of rows but the wrong revenue, keep every sale exactly once, and label what the lookups don't know.

## Symptom

gold_sales_wide has 6 rows, like sales, but its revenue is 140.00 against 120.00 in sales, and sale 6 isn't there.

## Before you start

- LM-04
- E35

## What this run proves

- Your repaired job ran on this PC with DuckDB and gold_sales_wide has every sale once, with its product, category and current store name.
- sales, products, categories and stores are unchanged.

## What it doesn't prove

- The same join in a Fabric warehouse or a Spark notebook, where a dimension is usually deduplicated by the load that writes it.
- A dimension that keeps history on purpose, where each sale needs the row that was current on its date (E78 covers that).
