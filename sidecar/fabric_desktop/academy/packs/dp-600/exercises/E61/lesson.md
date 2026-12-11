# Profile, then dedupe customers on the business key

The CRM extract has repeated customers: some rows are exact copies, others are older versions or have the code typed as ' c001'. The customer dimension needs one row per customer code.

## What you'll do

Profile a customer extract to find duplicates hidden by case and spaces in the business key, then keep the most recently updated row per normalized key.

## Background

Profile before you clean. Count rows against distinct keys, then distinct normalized keys (upper case, trimmed): the gap shows duplicates that a plain DISTINCT won't catch. Power Query's column profile and the app's data profiling show the same numbers.

To keep one row per key, number the rows within each normalized key, newest first, and keep row 1. Exact copies and older versions both drop out.

## Steps

1. Profile: compare count(*), count(DISTINCT customer_code) and count(DISTINCT upper(trim(customer_code))).
2. Number rows per upper(trim(customer_code)) by updated_at, newest first.
3. Create customers_clean with the normalized code and the newest row's name, email and updated_at.

## What this run proves

- Your SQL ran on this PC with DuckDB; customers_clean has one row per normalized customer code, with the newest details.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- Fuzzy matching of names, such as 'Alder' and 'Alder Co', which needs a matching tool or a rule the business agrees.

## Microsoft Learn

- [Using the data profiling tools](https://learn.microsoft.com/power-query/data-profiling-tools)
- [SELECT - OVER clause (Transact-SQL)](https://learn.microsoft.com/sql/t-sql/queries/select-over-clause-transact-sql)
