# Dynamic RLS with USERPRINCIPALNAME and a security table

Harbor Outfitters now has forty sales reps, and some cover two regions. A role per region no longer scales. The Rep Access table lists each rep's sign-in name and the regions they cover, and it should decide what each rep sees. Reps mustn't browse the access list itself.

## What you'll do

Replace a role per region with one dynamic role that reads each user's regions from a security table, using the signed-in user's name.

## What the change set must hold

- One role, Sales Reps, with read permission.
- A filter on Store that keeps the regions listed for the signed-in user in Rep Access, found with USERPRINCIPALNAME().
- A filter on Rep Access so a rep sees only their own rows, and Rep Access hidden from report view.
- No filter on Sales.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## Before you start

- E05

## What this run proves

- Your change set adds one Sales Reps role whose Store filter uses USERPRINCIPALNAME() and Rep Access[Region], filters Rep Access to the signed-in user, leaves Sales unfiltered and hides Rep Access, read from the model definition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- Which rows a given rep would see. The filters are compared as text, not run as any user.
- Testing as a role or as another user, which Power BI Desktop and the service offer with View as.

## Read on Microsoft Learn

- [Row-level security with Power BI](https://learn.microsoft.com/fabric/security/service-admin-row-level-security)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/analysis-services/tmdl/tmdl-overview)
