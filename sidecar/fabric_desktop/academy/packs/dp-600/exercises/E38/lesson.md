# Query a semantic model's OneLake export as Delta

The finance team's ContosoSales semantic model has OneLake integration on, so each refresh writes its tables to OneLake as Delta. A data scientist wants sales by category from those files without going through the model, and needs to match the report, which shows a (Blank) category.

## What you'll do

Read the Delta tables a semantic model exports to OneLake, rebuild a measure from the exported columns, keep the rows that don't match a product the way the report shows them, and record which export version you read.

## Background

With OneLake integration turned on, an import-mode semantic model writes its tables to OneLake as Delta tables after each refresh, under the model's folder in `Tables/<table name>`. Lakehouse shortcuts, notebooks and SQL can then read them like any Delta table.

The export holds the model's data, not its logic. Measures are DAX definitions, not columns, so a Total Sales measure has to be rebuilt from the exported columns, here Quantity times UnitPrice. Relationships aren't applied either: a sale whose ProductKey has no product row shows under (Blank) in the report, and an inner join would drop it.

Each refresh writes a new version of the exported tables. The export is only as fresh as the model's last refresh, so record the version you read.

## Steps

1. Read Tables/Sales and Tables/Product from the export folder as Delta tables.
2. Join them the way the model's relationship works, with unmatched sales under the category (Blank), and add up Quantity times UnitPrice per category.
3. Write out/sales_by_category.json with by_category, sales_rows and export_version (the Sales table's version).

## What this run proves

- Your script ran on this PC and read the exported Delta tables, rebuilt the measure, kept the unmatched sale under (Blank) and recorded the latest export version.

## What it doesn't prove

- A real semantic model's OneLake export: the given code writes a folder shaped like one on this PC, and turning on OneLake integration and refreshing the model happen in Fabric.
- Reading the export through a lakehouse shortcut or the SQL analytics endpoint.

## Microsoft Learn

- [OneLake integration for semantic models](https://learn.microsoft.com/power-bi/enterprise/onelake-integration-overview)
- [Delta Lake table format in Fabric](https://learn.microsoft.com/fabric/fundamentals/delta-lake-interoperability)
