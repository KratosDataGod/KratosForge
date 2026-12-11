# Role-playing date dimension: order, ship and due dates

fact_orders has three date keys. Joining dim_date three times in every query is confusing, and reports mix up which month is which. You'll give each role its own view.

## What you'll do

Let one date dimension play three roles, order, ship and due date, through views with their own column names, so a query can group by order month and ship month at once and find late shipments.

## Background

A role-playing dimension is one dimension used for several relationships, such as a date used as order date, ship date and due date. In a star schema, each role gets its own view (or, in Power BI, its own table or an inactive relationship), with column names that say which role it is.

The views hold no data of their own, so the date table is maintained once.

Dates here are formatted with DuckDB's `strftime`; in a Fabric Warehouse the T-SQL is `FORMAT` or `CONVERT`, and the rest of the query is the same.

## Steps

1. Create dim_order_date over dim_date with order_date_key, order_date and order_month.
2. Create dim_ship_date and dim_due_date the same way, with ship_ and due_ names.
3. Run the final SELECT, which uses all three.

## What this run proves

- Your SQL ran on this PC with DuckDB; the three role views let one query group by order and ship month and count late shipments correctly.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- Inactive relationships and USERELATIONSHIP in a Power BI model, the model-side way to play roles.

## Microsoft Learn

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
- [Create date tables in Power BI Desktop](https://learn.microsoft.com/power-bi/guidance/model-date-tables)
