# Convert text dates and decimals with TRY_CAST and a rejects table

A payments extract arrives as text. Most rows are fine, but a few have a nonexistent date, a word in the amount or no date at all. Amounts above 999 use a comma as the thousands separator.

## What you'll do

Convert a text extract's dates and amounts to DATE and DECIMAL, loading rows that convert and sending rows that don't to a rejects table with a reason, instead of failing the whole load.

## Background

CAST fails the whole statement on the first value it can't convert. TRY_CAST returns NULL instead, so you can load the rows that convert and route the rest to a rejects table for someone to fix. Fabric Warehouse T-SQL has TRY_CAST too.

Clean known formats before converting: removing the thousands comma lets '1,200.00' convert. Decide which NULLs are errors: a missing payment date is.

## Steps

1. Convert paid_on with TRY_CAST(... AS DATE) and amount with TRY_CAST(replace(amount, ',', '') AS DECIMAL(10,2)).
2. Create payments(id, paid_on, amount) from rows where both converted.
3. Create payment_rejects(id, reason) from the other rows.

## What this run proves

- Your SQL ran on this PC with DuckDB; payments holds the rows that convert, typed, and payment_rejects lists the others with a reason.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- Spark's or Power Query's conversion rules, which differ for some formats.

## Microsoft Learn

- [TRY_CAST (Transact-SQL)](https://learn.microsoft.com/sql/t-sql/functions/try-cast-transact-sql)
- [Data types in Power Query](https://learn.microsoft.com/power-query/data-types)
