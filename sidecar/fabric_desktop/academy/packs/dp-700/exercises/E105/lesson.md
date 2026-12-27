# Retire a view on purpose: one approved drop in a warehouse project

dbo.vw_SalesLegacy still converts sales into a currency the company stopped using last year, and its owner has signed off on removing it. Reports should move to a new dbo.vw_SalesByCustomer. The deploy must drop the legacy view and nothing else.

## What you'll do

Change a warehouse database project so its deploy drops exactly one retired view, the drop the team approved, adds the view that replaces it, and leaves every other object in place and building.

## Background

In a warehouse project in Git, deleting an object's file is how you ask the deploy to drop it. A reviewer reads the deploy plan for drops, because a drop can't be undone by the next deploy. That's why a drop should be named and approved, not a side effect.

Retire safely: add the replacement first, make sure nothing else in the project reads the object you're removing, then delete its file. A view built on the retired one would stop building as soon as it goes.

## Steps

1. Add dbo/Views/vw_SalesByCustomer.sql: Name and Sales (the sum of Orders.Amount) per customer, read from the tables.
2. Delete dbo/Views/vw_SalesLegacy.sql with a delete section.
3. Leave the tables and dbo.vw_CustomerOrders as they are.

## What this run proves

- The project builds on this PC, the deploy drops only dbo.vw_SalesLegacy and rebuilds nothing, and the new view returns the right sales per customer on the sample rows.

## What it doesn't prove

- A Fabric warehouse building or deploying the project, or the deploy's own drop warnings; DuckDB builds the tables and views on this PC.
- Whether any report outside the project still reads the retired view; Fabric's lineage and impact analysis show that.

## Microsoft Learn

- [Source control with Warehouse](https://learn.microsoft.com/fabric/data-warehouse/source-control)
- [Develop warehouse projects in Visual Studio Code](https://learn.microsoft.com/fabric/data-warehouse/develop-warehouse-project)
