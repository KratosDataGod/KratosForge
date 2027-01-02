# Land files in Delta with schema enforcement

A shop sends its orders as a CSV file every day. Day 2's file has a new channel column and one order whose amount reads n/a. The lakehouse table must keep its types, keep every good order, and say which order was set aside.

## What you'll do

Land two days of order files in one Delta table with fixed types: let the table refuse rows that don't fit, set those rows aside, and add a new column on purpose rather than by accident.

## Background

A Delta table has a schema, and a write that doesn't match it is refused: that is schema enforcement. It stops a file with text in a number column, or a misspelled column, from quietly changing the table.

When a change is wanted, such as a new column, you evolve the schema on purpose: in delta-rs, `schema_mode='merge'` on the write adds the new column, and earlier rows read it as empty. In a Fabric notebook the same choice is Spark's `mergeSchema` option.

Rows that can't be typed shouldn't be dropped silently or written as empty values. Set them aside with the reason, so someone can fix the source.

## Steps

1. Write day 1 to tables/orders with order_id as a whole number, order_date as a date and amount as a decimal number (Float64).
2. Read day 2 as text, cast it to the same types and put the rows whose amount isn't a number in out/rejected.csv.
3. Append the good day 2 rows, adding the channel column on purpose, and keep the snapshot lines at the end.

## What this run proves

- Your script ran on this PC and left a two-version Delta table with the right types, the six good orders and the new column, with the bad order set aside.

## What it doesn't prove

- A Fabric lakehouse or Spark's mergeSchema option; delta-rs writes the same Delta format on this PC.
- Loading through a pipeline or Dataflow Gen2, which is the other way files often land.

## Microsoft Learn

- [Delta Lake table format in Fabric](https://learn.microsoft.com/fabric/fundamentals/delta-lake-interoperability)
- [Lakehouse and Delta tables](https://learn.microsoft.com/fabric/data-engineering/lakehouse-and-delta-tables)
- [Load data into a lakehouse with a notebook](https://learn.microsoft.com/fabric/data-engineering/lakehouse-notebook-load-data)
