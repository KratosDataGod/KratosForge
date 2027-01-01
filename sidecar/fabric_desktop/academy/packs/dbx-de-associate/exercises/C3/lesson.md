# Capstone: a governed enterprise data platform

The finance team is moving to one governed catalog. A bank's tool writes raw files, engineers build curated tables, finance admins need everything, EMEA analysts may only see their own region with PII masked, and auditors read one old ledger. Last week someone merged a grant change in a hurry.

## What you'll do

Fill in every null and empty list in uc.json so the platform meets every need in its needs section. You work in six stages, and each one is checked:

1. Catalog layout and managed storage.
2. Managed and external tables.
3. Least-privilege grants to groups.
4. A row filter and a column mask.
5. An ABAC policy on governed tags.
6. A CI workflow, with access tests that run before deploy.

On top of the stages, the checker holds your grants to the access matrix: for every principal and every table, the read is allowed or denied, and both directions are checked.

## Start with the access matrix

Before you touch uc.json, write down who may read what. Five principals and four tables give twenty cells. EMEA analysts read transactions only through the row filter, but that is still an allowed read.

| Principal | raw.bank_feed | raw.legacy_ledger | curated.transactions | curated.customers |
| --- | --- | --- | --- | --- |
| data_engineers | ? | ? | ? | ? |
| finance_admins | ? | ? | ? | ? |
| emea_analysts | ? | ? | ? | ? |
| auditors | ? | ? | ? | ? |
| sp-fin-deploy | ? | ? | ? | ? |

The same table goes in `ci.access_tests`, one entry per cell, so the Unit tests step checks it on every push.

## Stage 1: managed storage

A managed storage location can be set on the metastore, a catalog or a schema. A managed table uses the most specific one: the schema's, else the catalog's, else the metastore's. Databricks recommends the catalog level for isolating a catalog's data. The location must be inside an external location.

```sql
CREATE CATALOG finance MANAGED LOCATION 's3://<bucket>/<path>/';
```

## Stage 2: managed and external tables

- A managed table's files live in the managed storage of its schema or catalog. Managed tables are the default and recommended type.
- Dropping a managed table purges its data files after the recovery period. UNDROP works for 7 days by default.
- An external table has a LOCATION inside an external location. Dropping it leaves its files in cloud storage.
- ALTER TABLE ... SET MANAGED converts an external Delta table in place. The old files are kept for 14 days so you can roll back.
- Creating an external table needs CREATE EXTERNAL TABLE on the external location, plus USE CATALOG, USE SCHEMA and CREATE TABLE.

## Stage 3: grants

- To read a table you need USE CATALOG on the catalog, USE SCHEMA on the schema and SELECT on the table or on a parent of it.
- SELECT on a schema covers every current and future table in it. SELECT on a catalog covers every schema in it.
- MODIFY lets you change data, and needs SELECT too.
- In SQL a service principal is named by its application ID, in backticks.
- Grant by name. ALL PRIVILEGES and MANAGE give far more than reading or building needs.

```sql
GRANT USE CATALOG ON CATALOG finance TO emea_analysts;
GRANT USE SCHEMA, SELECT ON SCHEMA finance.curated TO emea_analysts;
REVOKE SELECT ON CATALOG finance FROM some_group;
```

Look hard at the grants already in uc.json. One of them breaks your matrix.

## Stage 4: row filter and column mask

A row filter function returns a BOOLEAN; rows where it returns FALSE are left out. It applies to everyone who can read the table, so the function must let through every group that needs all rows. A column mask returns a value of the same type as the column. Both are set on the table, not on a view.

```sql
ALTER TABLE finance.curated.transactions
  SET ROW FILTER finance.governance.region_filter ON (region);
ALTER TABLE finance.curated.transactions
  ALTER COLUMN card_number SET MASK finance.governance.card_mask;
```

## Stage 5: ABAC

- Governed tags describe the data. Columns don't inherit tags from their table, so tag each column.
- A policy attached to the catalog covers every schema and table, including ones added later. Databricks recommends the highest applicable level.
- TO names who the policy applies to; EXCEPT names who is exempt and sees real values.
- Only one distinct mask can resolve for a column and user. If two apply, Databricks blocks access with an error. A hand-applied mask counts.
- Policies only restrict tables users can already read. They still need SELECT.

```sql
ALTER TABLE finance.curated.customers ALTER COLUMN tax_id SET TAGS ('pii' = 'tax_id');

CREATE POLICY mask_pii
ON CATALOG finance
COLUMN MASK finance.governance.redact
TO data_engineers, emea_analysts EXCEPT finance_admins
FOR TABLES
MATCH COLUMNS has_tag('pii') AS col
ON COLUMN col;
```

## Stage 6: CI

- databricks bundle validate checks the bundle; databricks bundle deploy with `-t` and a target name deploys it. With no -t it uses the default target.
- Run the tests before the deploy step, so a failing test stops the workflow before anything changes.
- Use a service principal for CI/CD. For OAuth machine-to-machine sign-in the CLI reads DATABRICKS_HOST, DATABRICKS_CLIENT_ID and DATABRICKS_CLIENT_SECRET. Keep the secret in the CI system's secret store.

In this model, `ci.access_tests` is your access matrix as test cases, and the Unit tests step checks each case against the grants. That is a design for this capstone, not a Databricks feature: in a real repository you would write those tests yourself. Ask one question of your tests: would they fail on last week's change?

## What this run proves

- Your model sets managed storage on the catalog, gives each table the right type, location and conversion, grants each group and the CI service principal exactly what it needs, holds the access matrix for every principal and table including the denied reads, filters and masks transactions by group, masks every pii-tagged column with one ABAC policy without clashing with the hand-applied mask, and ships through a workflow that validates, tests and deploys to prod as the service principal, checked against a model on this PC.
- Your access tests cover all twenty principal and table pairs, so the grant change merged last week fails the Unit tests step before Deploy.

## What it doesn't prove

- That anything is created, granted, filtered, masked or deployed: no Unity Catalog metastore, cloud storage, workspace or CI runner is used here.
- The SQL itself and the Python of the access tests: E59 to E64 and E49 practise those.
- Who may create catalogs, governed tags and policies, conversion requirements such as the runtime version, and policy quotas.
- The bundle's own files and targets: E46 to E50 cover them.

## Portfolio

Keep three things from this capstone: the access matrix, a short governance decision record (why each table has its type, why each grant sits at its level, why card_number stays untagged), and the CI log of a run where the access tests caught a bad grant.
