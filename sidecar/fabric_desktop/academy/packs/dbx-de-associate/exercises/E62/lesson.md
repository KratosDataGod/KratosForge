# Least privilege for a job's service principal and a group

The orders_etl job is moving to the service principal sp-orders-etl, and the bi_readers group needs the gold layer. Write the grants from nothing.

## What you'll do

Fill grants in uc.json with the least privileges each principal needs. One entry is one privilege on one securable.

## Privileges you'll need

- USE CATALOG and USE SCHEMA: needed to reach anything inside. They give no data on their own.
- SELECT: query a table or view.
- MODIFY: insert, update and delete rows. The principal must also have SELECT on the table.
- CREATE TABLE: create tables in a schema.
- READ FILES: read files directly from an external location.
- MANAGE: manage privileges, transfer ownership, rename and drop. Not for a job that only moves data.
- ALL PRIVILEGES: everything that applies to the object and its children. Avoid it.

A privilege on a schema applies to every current and future table in it.

## Service principals in SQL

A service principal is named by its application ID. The ID has hyphens, so it goes in backticks.

```sql
GRANT USE CATALOG ON CATALOG ops TO `8d3f6a21-5c4e-4b9a-a7d2-1e6f0c9b3a57`;
GRANT READ FILES ON EXTERNAL LOCATION landing TO `8d3f6a21-5c4e-4b9a-a7d2-1e6f0c9b3a57`;
GRANT USE SCHEMA, SELECT ON SCHEMA ops.bronze TO `8d3f6a21-5c4e-4b9a-a7d2-1e6f0c9b3a57`;
```

Work out the silver grants and the bi_readers grants yourself.

## What this run proves

- Your grants let the service principal, named by its application ID, read landing files and bronze tables and create and change silver tables, let bi_readers read every current and future object in ops.gold, and give neither principal anything broader, as the Unity Catalog privilege docs describe, checked against a model on this PC.

## What it doesn't prove

- That the job runs as the service principal, or that the grants work: no workspace, job or Unity Catalog metastore is used here.
- Compute permissions, the job's own permissions, and ownership of the tables the job creates.
