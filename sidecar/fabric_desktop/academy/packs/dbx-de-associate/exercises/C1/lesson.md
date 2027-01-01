# Capstone: retail lakehouse, bronze to gold from arriving order files

A shop's tills drop order files into a landing folder during the day. Files are sent twice, orders are
corrected or cancelled days later, a correction can arrive after a newer one, and some records are
broken. Last week the tills started sending a new field, `channel`, and the BI team wants sales by
channel. Finance wants proof that every order is accounted for and that gold adds up to silver.

You build the whole pipeline in one script, in five stages. The starter plays two scheduled runs of
the job, with the tills sending more files in between. Don't change its `deliver` step.

## Stage 1: bronze, incremental, while the schema changes

Each file holds one JSON record per line, and every value is text. Read the folder as a stream:

```python
schema = StructType([StructField(c, StringType()) for c in FIELDS])   # every field as text
(spark.readStream.format("json").schema(schema).load("Files/landing/orders")
    .writeStream
    .option("checkpointLocation", "Files/checkpoints/bronze_orders")
    .option("mergeSchema", "true")
    .trigger(availableNow=True)
    .toTable("bronze.orders"))
```

- `trigger(availableNow=True)` takes every file that arrived since the last run, writes it and stops.
  The checkpoint remembers which files it took, so keep the folder the same on every run.
- A field that a file doesn't have is NULL, so older files give a NULL `channel`.
- **Schema enforcement.** Delta rejects a write with a column the table doesn't have: all inserted
  columns must exist in the target table. bronze.orders was created before `channel` existed.
- **Schema evolution.** The `mergeSchema` option on a batch or streaming write adds the new columns to
  the end of the table. Rows already there get NULL in them.

**On Databricks, Auto Loader does this stage.** `format("cloudFiles")` with `cloudFiles.format` set to
`json` and a `cloudFiles.schemaLocation` infers the schema and tracks it over time. When a new column
arrives in the default mode, `addNewColumns`, the stream adds the column to its schema and fails with
`UnknownFieldException`; the next run resumes with the new schema, which is why the docs suggest
running it in a job. Other modes are `rescue`, `failOnNewColumns` and `none`. Auto Loader can't run on
this PC, so here you give the schema yourself and let `mergeSchema` evolve the table. Exercises E10,
E11 and E12 practise the Auto Loader options.

## Stage 2: silver, clean and MERGE

1. **Repeats and versions.** `dropDuplicates()` removes records sent twice. An order can have several
   records: the latest `updated_at` wins, whatever order the files arrived in. Rank with
   `row_number()` over `Window.partitionBy("order_id").orderBy(F.col("updated_at").desc())`.
2. **Types.** `try_cast(x AS INT)` and `try_cast(x AS DECIMAL(10,2))` give NULL for a value they can't
   read, where `cast` fails the job when ANSI mode is on. `try_to_timestamp(order_ts, 'dd/MM/yyyy
   HH:mm')` gives NULL when the text doesn't match; `to_timestamp` raises an error on Databricks. Use
   them through `F.expr(...)`, and `F.coalesce` the two formats the tills send. (On this PC
   `to_timestamp` also gives NULL, so the difference only shows on Databricks.)
3. **Standard values.** Trim and upper-case `product_id`; trim and lower-case `status` and `channel`;
   a missing `channel` becomes `'unknown'`.

Then MERGE the latest record of every order into silver.orders in one commit:

```python
(DeltaTable.forName(spark, "silver.orders").alias("t")
    .merge(source.alias("s"), "t.order_id = s.order_id")
    .whenMatchedDelete(condition="NOT s.keep")       # cancelled, or a correction broke it
    .whenMatchedUpdate(condition="s.updated_at > t.updated_at", set=columns)
    .whenNotMatchedInsert(condition="s.keep", values=columns)
    .execute())
```

The source needs one row per order: Databricks refuses a MERGE where several source rows match one
target row. `WHEN MATCHED` clauses are tried in order, so the delete comes first.

## Stage 3: quality rules and the quarantine

Judge each order by its latest record. The first rule it breaks is its reason:

| Order | Rule | Reason |
| --- | --- | --- |
| 1 | customer_id is NULL or blank | `missing customer_id` |
| 2 | qty is NULL or not above 0 | `bad qty` |
| 3 | unit_price is NULL or below 0 | `bad unit_price` |
| 4 | order_ts is NULL (neither format matched) | `bad order_ts` |

Compute the reason with one `when()` chain, NULL when no rule is broken, and split on it. A
comparison with NULL is neither true nor false, so `qty <= 0` doesn't catch a missing qty: test for
NULL yourself. silver.orders_quarantine keeps `order_id`, `updated_at` and `reason`. Rebuild it on
every run, so an order a correction fixes leaves it.

## Stage 4: gold for BI

- **gold.daily_sales**, a table: per order date and channel, `orders`, `customers` (distinct),
  `units`, `revenue` and `avg_order_value` (the mean order value, rounded to 2 places). Cast the
  counts to BIGINT and the money to DECIMAL(12,2), as the table's consumers expect.
- **gold.sales_for_bi**, a view: one row per silver order with the product's name and category.
  A view stores no data; its query runs each time it is read, so it is always current. A
  materialized view stores its results and is refreshed. On Databricks you write
  `CREATE OR REPLACE VIEW gold.sales_for_bi AS SELECT ...`. A view can't be kept on this PC, so save
  the rows the view returns as a table with the same name. Use a left join: an order for a product
  that isn't in bronze.products still belongs in BI, as `'Unknown'`.

## Stage 5: reconciliation

Write ops.reconciliation with `check`, `expected`, `actual` (both DECIMAL(18,2)) and `ok`:

| check | expected | actual |
| --- | --- | --- |
| `orders accounted for` | distinct order_id in bronze | silver orders + quarantined orders + cancelled orders |
| `units in gold.daily_sales` | sum of qty in silver | sum of units in gold.daily_sales |
| `revenue in gold.daily_sales` | sum of qty * unit_price in silver | sum of revenue in gold.daily_sales |
| `revenue in gold.sales_for_bi` | the same silver revenue | sum of revenue in gold.sales_for_bi |

A cancelled order is one whose latest record breaks no rule and has status `cancelled`. Count orders,
not records: a repeat or a correction is not a new order.

## How it runs here

Your code runs as one script on this PC with DuckDB's PySpark-compatible API, not Apache Spark. Delta
tables are written by delta-rs, every stream runs as availableNow, and `DeltaTable.merge` runs a real
MERGE. Your work is checked after the starter's two runs on the practice files, again on files you
haven't seen (where `channel` first appears in the second arrival), and by running the whole script a
second time.

## Before you start

- E06 and E07: file streams, availableNow and checkpoints
- E11: Auto Loader schema evolution modes
- E19 and E24: cleaning, deduplication and aggregates
- E26: MERGE with deletes
- E28: views, tables and materialized views for BI
- E31: quality rules and a quarantine table
