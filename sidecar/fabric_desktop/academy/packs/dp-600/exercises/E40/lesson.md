# A reusable table function (inline TVF pattern)

Finance asks for store sales by month, by quarter and for custom ranges, and each query is a copy with different dates. A bug in one copy counted the first day of the next month twice.

## What you'll do

Write a table function that takes a start and an end date and returns sales by store for that half-open range, so every caller asks for a period the same way.

## Background

In T-SQL, an inline table-valued function (`CREATE FUNCTION ... RETURNS TABLE AS RETURN SELECT ...`) is a parameterized view: the caller passes values and reads the result like a table, and the optimizer inlines its SELECT. Fabric Warehouse supports inline table-valued functions.

DuckDB writes the same idea as a table macro: `CREATE MACRO name(a, b) AS TABLE SELECT ...`. Use a half-open range, `sale_date >= start_date AND sale_date < end_date`, so back-to-back periods never share a day.

## Steps

1. Create a table macro sales_between(start_date, end_date).
2. Return store_name and sales (the sum of amount) for sale_date in the half-open range.
3. Run the final SELECT, which calls it for February and for March.

## What this run proves

- Your SQL ran on this PC with DuckDB; the function returns each period's store sales from its own parameters, with no day counted twice.

## What it doesn't prove

- That the T-SQL CREATE FUNCTION spelling runs on a Fabric Warehouse; DuckDB writes the same idea as a table macro.
- Scalar functions, which this exercise doesn't use.

## Microsoft Learn

- [CREATE FUNCTION (Transact-SQL)](https://learn.microsoft.com/sql/t-sql/statements/create-function-transact-sql)
- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
