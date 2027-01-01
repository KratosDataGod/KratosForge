# A stored procedure that upserts a dimension

Each night a pipeline lands the CRM's customers in dbo.StgCustomer. The warehouse project needs the step that brings dbo.DimCustomer up to date: a view that says which customers are new or changed, and a procedure the pipeline calls to apply them.

## What you'll do

Add to a warehouse project a view that finds new and changed customers in a staging table, and a stored procedure that updates and inserts them into the customer dimension, each in its own file where Fabric's layout puts it.

## Background

In a Fabric warehouse, a stored procedure groups the T-SQL a pipeline runs as one step: here an UPDATE for changed rows and an INSERT for new ones (a MERGE statement is another way). Keeping the change detection in a view makes it testable on its own: you can query it and see exactly what the procedure would apply.

Comparing columns that can be NULL needs care: `NULL <> 'Chicago'` isn't true, so a customer whose city goes from empty to Chicago would be missed. Wrap both sides in ISNULL (or use IS DISTINCT FROM).

In a warehouse project each object is one file: views under dbo/Views, procedures under dbo/StoredProcedures.

## Steps

1. Add dbo/Views/vw_CustomerChanges.sql: every staging customer that is new (ChangeType 'insert') or whose name or city changed ('update').
2. Add dbo/StoredProcedures/usp_UpsertDimCustomer.sql: update the changed customers and insert the new ones from the view, setting UpdatedAt.
3. Leave the two tables as they are, so a deploy only adds.

## What this run proves

- The project builds on this PC with the view and procedure in their places, a deploy only adds, and the view returns exactly the new and changed customers on the sample rows.

## What it doesn't prove

- What the procedure does when it runs: procedures are read but not run on this PC, so its UPDATE and INSERT aren't checked.
- A Fabric warehouse building or deploying the project, or a pipeline calling the procedure.

## Microsoft Learn

- [Stored procedures in Fabric Data Warehouse](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area)
- [Source control with Warehouse](https://learn.microsoft.com/fabric/data-warehouse/source-control)
- [Ingest data into the Warehouse](https://learn.microsoft.com/fabric/data-warehouse/ingest-data)
