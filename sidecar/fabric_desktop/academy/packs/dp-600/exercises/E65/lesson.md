# Money totals: float versus decimal

Invoice lines arrive from an API as floating-point numbers. The reconciliation job says invoice totals don't match their headers by a fraction of a cent, and auditors want exact totals.

## What you'll do

Total invoice lines that arrive as floating-point numbers so the totals are exact to the cent, by converting each amount to DECIMAL before adding.

## Background

FLOAT and DOUBLE store binary fractions, and most decimal amounts such as 0.10 have no exact binary form. Adding many of them leaves tiny errors: ten times 0.1 is 0.9999999999999999. DECIMAL(p, s) stores exact decimal digits, so money adds up to the cent.

Convert each amount to DECIMAL before aggregating. Converting after the sum hides the error by rounding, but the arithmetic was still done in floating point.

## Steps

1. Convert each line's amount to DECIMAL(12,2).
2. Sum per invoice into invoice_totals(invoice_id, total).
3. Run the final SELECT, which compares with the header totals.

## What this run proves

- Your SQL ran on this PC with DuckDB; invoice_totals holds exact DECIMAL totals that match every header.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- Rounding rules for tax or currency conversion, which need a business decision.

## Microsoft Learn

- [decimal and numeric (Transact-SQL)](https://learn.microsoft.com/sql/t-sql/data-types/decimal-and-numeric-transact-sql)
- [Data types in Power Query](https://learn.microsoft.com/power-query/data-types)
