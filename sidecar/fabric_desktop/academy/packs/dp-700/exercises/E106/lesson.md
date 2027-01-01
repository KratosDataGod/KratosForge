# A returns report that stops on an ambiguous column, a bad date and a zero quantity

The returns report has stopped running. The returns feed is typed by hand, so some dates aren't real dates and one return has a quantity of zero. Finance still wants every return in the report, with what can't be worked out left empty.

## What you'll do

Read the errors a T-SQL query raises and fix each cause: qualify an ambiguous column, convert text dates without stopping on bad ones, and divide without failing on zero, while keeping every row.

## Background

A query stops at its first error, so fixing one often shows the next. Three errors are common. One is a column name that two joined tables both have (ambiguous column name, error 209 in T-SQL). Another is a CAST of text that isn't a valid value (conversion failed, error 241). The third is a division by zero (error 8134).

The fixes keep the rows: qualify every column with its table alias, use TRY_CAST so a bad value becomes NULL instead of stopping the query, and divide by NULLIF(x, 0) so a zero gives NULL. Filtering the bad rows out hides the problem from the people who must fix the source.

DuckDB on this PC stops on the first two the same way. It doesn't stop on a division by zero: it returns infinity, which is just as wrong in a report.

## What this run proves

- Your query ran on DuckDB on this PC and returned all four returns with the right dates and refunds per unit, unknowns left empty.

## What it doesn't prove

- The T-SQL error numbers and messages a Fabric Warehouse shows. DuckDB's messages differ, and it returns infinity for a division by zero instead of stopping.
- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint. The T-SQL spelling may differ.

## Microsoft Learn

- [TRY_CAST (Transact-SQL)](https://learn.microsoft.com/sql/t-sql/functions/try-cast-transact-sql)
- [NULLIF (Transact-SQL)](https://learn.microsoft.com/sql/t-sql/language-elements/nullif-transact-sql)
- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
