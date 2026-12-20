# Broken: fact rows whose keys don't line up with their dimensions

The sales model shows less revenue than the CRM, a known customer under Unknown customer, and every order outside the calendar. fact_sales is loaded by the SQL in your workspace; the dimensions are right and stay as they are. A code a dimension doesn't have should get its unknown member, -1.

## What you'll do

Diagnose why a fact load drops orders and points others at the wrong or a missing dimension row, repair the key lookups and the date key, and prove every fact row finds its dimensions.

## Symptom

fact_sales has 3 of the 5 orders, order 2 is on the unknown customer, and none of its rows join to dim_date.

## Before you start

- LAB-03
- E25

## What this run proves

- Your repaired load ran on this PC with DuckDB and fact_sales has every order once, with the right customer, product and date keys.
- Every customer_key, product_key and date_key in fact_sales exists in its dimension, and the dimensions and staging table are unchanged.

## What it doesn't prove

- The same load into a Fabric warehouse, where keys are usually looked up in a stored procedure or a dataflow.
- Late-arriving dimension members, which need an inferred member added to the dimension instead of -1.
