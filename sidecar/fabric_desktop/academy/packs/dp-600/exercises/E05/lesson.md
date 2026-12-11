# Static row-level security roles in TMDL

Harbor Outfitters' regional managers will share one sales report. The West manager may see only West stores and the East manager only East stores. The model already relates Sales to Store, so a filter on Store reaches the sales rows.

## What you'll do

Add two row-level security roles that each keep one region's stores, and the sales that belong to them, by filtering the dimension table.

## What the change set must hold

- A role named West Region with read permission that keeps only rows where Store[Region] is "West".
- A role named East Region that does the same for "East".
- No filter on Sales itself: the Store filter reaches it through the relationship.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## What this run proves

- Your change set adds the West Region and East Region roles with read permission, each with a row filter on Store for its own region and no filter on Sales, read from the model definition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- That the filter keeps the right rows. The DAX filter is compared as text, not run against data.
- Role membership. People and groups are assigned to roles in the service, after the model is published.

## Read on Microsoft Learn

- [Row-level security with Power BI](https://learn.microsoft.com/fabric/security/service-admin-row-level-security)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/analysis-services/tmdl/tmdl-overview)
