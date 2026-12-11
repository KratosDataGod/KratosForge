# Bridge table for customers and shared accounts

A customer can hold several accounts and an account can have several holders. The holders extract repeats rows and spells names in different cases. Reports show balance by customer and the bank's total.

## What you'll do

Build a bridge table between customers and accounts from the holders list, one row per customer and account, so balances by customer include joint accounts once per holder and the grand total counts each account once.

## Background

A many-to-many relationship between two dimensions, here customers and accounts, needs a bridge table with one row per pair. A query then goes customer to bridge to fact.

Balance by customer counts a joint account under each holder; that's correct per customer, but those rows don't add up to the total. Compute the total from the fact itself. Duplicate pairs in the bridge double a customer's balance, so keep the pairs unique.

## Steps

1. Look up customer_key by name (ignoring case) and account_key by account number.
2. Create bridge_customer_account(customer_key, account_key) with each pair once.
3. Run the final SELECT.

## What this run proves

- Your SQL ran on this PC with DuckDB; the bridge has each customer and account pair once, so balances by customer and the total are right.

## What it doesn't prove

- That the same SQL runs unchanged on a Fabric Warehouse or SQL analytics endpoint; the T-SQL spelling differs in places, which the lesson names.
- A many-to-many relationship in a Power BI model, which uses the bridge with a bi-directional filter.

## Microsoft Learn

- [Many-to-many relationship guidance](https://learn.microsoft.com/power-bi/guidance/relationships-many-to-many)
- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
