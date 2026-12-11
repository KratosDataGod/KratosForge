# Surrogate keys and the unknown member

dim_customer has a surrogate key per customer and an Unknown member with key 0. Tonight's staging brings a changed city and two new customers, and some sales arrive with a customer code the dimension doesn't know or with none at all.

## What you'll do

Give new customers the next surrogate keys while keeping existing keys, update a changed city, and load facts so that a sale with an unknown or missing customer points at the unknown member instead of being lost.

## Background

A surrogate key is a number the warehouse owns, separate from the source's business key. Once given, it never changes, because facts store it. New business keys get the next numbers; existing ones keep theirs. Renumbering the whole dimension with ROW_NUMBER() on every load moves keys, and old facts then point at the wrong customer.

An unknown member (often key 0 or -1) gives every fact a valid key. A sale with a missing or unrecognized customer points at it, so it still counts in totals and stands out in reports.

## Steps

1. Update city for customers that already exist (a type 1 change).
2. Insert new customer codes with keys after the current maximum, in customer_code order.
3. Create fact_sales(sale_id, customer_sk, amount), mapping unknown or missing codes to key 0.

## What this run proves

- Your SQL ran on this PC with DuckDB; existing keys stayed, new customers got the next keys, and every sale points at a customer or at the Unknown member.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names. Fabric Warehouse IDENTITY columns are another way to assign keys.
- Type 2 history, which E47 covers.

## Microsoft Learn

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
- [T-SQL surface area in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
