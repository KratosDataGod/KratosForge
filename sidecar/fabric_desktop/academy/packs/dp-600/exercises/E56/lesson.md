# Balances that must not be summed over time

Finance's monthly report adds up every daily balance snapshot, so January looks like double the money the bank holds. Snapshots aren't taken every day for every account.

## What you'll do

Report each month's closing balance as the sum over accounts of each account's last snapshot in the month, because a balance adds up across accounts but not across days.

## Background

A balance is semi-additive: it adds up across accounts or customers, but not across time. A month's balance is the balance at the end of the month, so take each account's last snapshot in the month and add those across accounts.

Don't assume a snapshot exists on the last calendar day; take the latest one that does.

## Steps

1. For each account and month, find the latest snapshot_date in the month.
2. Take the balance on that date.
3. Add those balances across accounts per month into monthly_balance(month_start, closing_balance).

## What this run proves

- Your SQL ran on this PC with DuckDB; monthly_balance takes each account's last snapshot per month and adds across accounts only.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- The DAX version of the same rule, which a semantic model measure would use.

## Microsoft Learn

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
- [SELECT - OVER clause (Transact-SQL)](https://learn.microsoft.com/sql/t-sql/queries/select-over-clause-transact-sql)
