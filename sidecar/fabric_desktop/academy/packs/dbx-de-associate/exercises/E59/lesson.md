# Managed and external tables: create, alter, drop, convert

The retail team is setting up the retail.sales schema in Unity Catalog. Decide which tables are managed and which are external, convert an old external table, and say what DROP TABLE does to each.

## What you'll do

Model the end state in uc.json: each table's type, the conversion, what a drop removes, and the grants data_engineers needs. The SQL you'd run in Databricks is below.

## Managed tables

A managed table's files live in the managed storage of its schema or catalog. Managed tables are the default and recommended type. Without USING iceberg, Databricks creates a Delta table.

```sql
CREATE TABLE retail.sales.orders (
  order_id BIGINT,
  amount   DECIMAL(10,2)
);
```

When you drop a managed table, Unity Catalog purges its data files after the recovery period. By default you can bring a dropped table back with UNDROP TABLE for 7 days.

```sql
DROP TABLE retail.sales.orders;
UNDROP TABLE retail.sales.orders;
```

## External tables

An external table has a LOCATION inside an external location registered in Unity Catalog. Dropping it removes the table from Unity Catalog but leaves its files in cloud storage.

```sql
CREATE TABLE retail.sales.partner_feed (
  feed_id BIGINT,
  payload STRING
)
LOCATION 's3://kf-retail-landing/partner_feed/';
```

To create one you need CREATE EXTERNAL TABLE on the external location, USE CATALOG on the catalog, and USE SCHEMA and CREATE TABLE on the schema.

```sql
GRANT USE CATALOG ON CATALOG retail TO data_engineers;
GRANT USE SCHEMA, CREATE TABLE ON SCHEMA retail.sales TO data_engineers;
GRANT CREATE EXTERNAL TABLE ON EXTERNAL LOCATION landing TO data_engineers;
```

## Convert external to managed

ALTER TABLE ... SET MANAGED converts an external Delta table in place. You need to own the table or have MANAGE on it. The old files stay in the external location for 14 days so you can roll back.

```sql
ALTER TABLE retail.sales.legacy_orders SET MANAGED;
```

## In the model

- `tables.<name>.type` is MANAGED or EXTERNAL. Only an external table has a location.
- `tables.<name>.convert` is the clause after ALTER TABLE, such as SET MANAGED.
- `on_drop.<name>` is removes_table_and_data or removes_table_keeps_files.
- Each grants entry is one privilege, as a GRANT leaves it.

## What this run proves

- Your model makes orders managed, keeps partner_feed external at the partner's path, converts legacy_orders with SET MANAGED, says what DROP TABLE removes for each type, and grants data_engineers exactly what creating an external table needs, as the Unity Catalog docs describe, checked against a model on this PC.

## What it doesn't prove

- That the statements run: no Unity Catalog metastore, cloud storage or external location is used here.
- Conversion requirements such as the runtime version, table protocol versions, or stopping OPTIMIZE jobs during the conversion.
- Managed storage locations set on a catalog or schema, and changing the recovery period.
