# Privileges down the hierarchy: catalog, schema, table

The analysts group has ALL PRIVILEGES on the sales catalog and a SELECT on each gold table. The data_engineers group can't run MERGE in sales.raw. Replace the grants with the least each group needs.

## What you'll do

Edit grants in uc.json so it holds the state your GRANT and REVOKE statements would leave. One entry is one privilege on one securable.

## How privileges flow

- Unity Catalog has a hierarchy: catalog, then schema, then table (and views, volumes, functions).
- A privilege granted on a parent applies to all current and future child objects.
- To read a table you need USE CATALOG on the catalog, USE SCHEMA on the schema and SELECT on the table, or on a parent of it. SELECT alone is not enough.
- USE CATALOG and USE SCHEMA don't give access to data on their own.
- MODIFY lets you insert, update and delete. You also need SELECT on the table, USE SCHEMA and USE CATALOG.
- CREATE TABLE on a schema lets you create tables there, with USE CATALOG and USE SCHEMA.
- ALL PRIVILEGES gives every privilege that applies to the object and its children. Avoid it for everyday access.

## The SQL

```sql
-- Take away the broad grant and the per-table grants
REVOKE ALL PRIVILEGES ON CATALOG sales FROM analysts;
REVOKE SELECT ON TABLE sales.gold.orders FROM analysts;
REVOKE SELECT ON TABLE sales.gold.customers FROM analysts;

-- Analysts: read every current and future table in sales.gold
GRANT USE CATALOG ON CATALOG sales TO analysts;
GRANT USE SCHEMA, SELECT ON SCHEMA sales.gold TO analysts;

-- Engineers: change rows in sales.raw
GRANT SELECT, MODIFY ON SCHEMA sales.raw TO data_engineers;
```

A group name with special characters, such as a hyphen, goes in backticks.

## What this run proves

- Your grants give analysts read access to every current and future table in sales.gold and nothing in sales.raw, and give data_engineers what creating and changing tables in sales.raw needs, with no ALL PRIVILEGES, as the Unity Catalog privilege docs describe, checked against a model on this PC.

## What it doesn't prove

- That the GRANT and REVOKE statements run, or who is in each group: no Unity Catalog metastore is used here.
- Ownership, MANAGE, BROWSE, and DENY policies.
