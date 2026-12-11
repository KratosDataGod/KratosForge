# From orders OLTP to a star: declare the grain

The orders system stores a header (customer, date, store, shipping fee) and its lines (product, quantity, price, discount). Analysts want sales by product and by day, so the fact needs the line's detail.

## What you'll do

Declare the grain of a sales fact as one order line, then build it from the order header and lines with a date key, the dimension keys and the line's net amount, keeping header-only amounts out.

## Background

The grain says what one fact row is. Declare it first, because it decides which dimensions the fact can have and which measures add up. At order-line grain, each row has a product, so sales by product add up correctly.

An amount recorded on the header, such as a shipping fee, belongs to the whole order. Copying it onto every line repeats it once per line. Keep it in an order-grain fact, or allocate it explicitly; don't copy it.

Dates here are formatted with DuckDB's `strftime`; in a Fabric Warehouse the T-SQL is `FORMAT` or `CONVERT`, and the rest of the query is the same.

## Steps

1. Join order_lines to orders to get each line's date, customer and store.
2. Compute date_key (yyyymmdd) and net_amount = quantity * unit_price - discount.
3. Create fact_sales with one row per order line, and leave the shipping fee out.

## What this run proves

- Your SQL ran on this PC with DuckDB; fact_sales has one row per order line with the right keys and net amounts.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- An order-grain fact for the shipping fee, which a full model would also have.

## Microsoft Learn

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
