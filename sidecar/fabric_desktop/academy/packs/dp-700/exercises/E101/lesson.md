# Broken: a daily sales summary that double counts after a join

Finance says the daily sales dashboard shows more shipping than the carrier billed, more orders than the order system has, and two rows called 'All regions' on 1 May. The summary is the SQL in your workspace. The dashboard expects the day's subtotal to read 'All regions' and a sale with no region to read exactly 'Unknown'.

## What you'll do

Diagnose why a grouped summary with subtotals overstates its totals after a join, repair the grain and the subtotal label, and prove every row adds up.

## Symptom

On 1 May the summary shows two 'All regions' rows, and the day's shipping is 21.00 while the carrier billed 13.00.

## Before you start

- LM-04
- E36

## What this run proves

- Your repaired summary ran on this PC with DuckDB and gold_daily_sales has the right orders, revenue and shipping for every region and every day.
- Each (sales_date, region_label) appears once, and orders and order_lines are unchanged.

## What it doesn't prove

- The same summary in a Fabric warehouse or a Spark notebook, where GROUPING and NULL ordering follow that engine's rules.
- Lines whose order is missing, which an inner join drops silently and needs its own check.
