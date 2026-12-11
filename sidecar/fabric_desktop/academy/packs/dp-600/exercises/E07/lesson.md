# Object-level security hides a salary column and table

Team leads at Harbor Outfitters plan shifts from the workforce model. They need employee names, departments and hours, but not pay. HR wants Salary and the whole Pay History table to be as if they don't exist for team leads, not just tucked out of sight.

## What you'll do

Use object-level security in a role to hide one column and one whole table from its members, while they keep every other employee field.

## What the change set must hold

- A role named Team Leads with read permission.
- Employee[Salary] secured with metadataPermission: none.
- The Pay History table secured with metadataPermission: none.
- Employee itself and its other columns left readable.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## Before you start

- E05

## What this run proves

- Your change set adds a Team Leads role with read permission in which Employee[Salary] and the Pay History table have metadataPermission none and the rest of Employee stays readable, read from the model definition on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- What a team lead's visuals show. OLS applies to workspace Viewers in the service; here only the definition is read.
- The restrictions Analysis Services places on OLS, such as on relationships and measures that touch a secured object.

## Read on Microsoft Learn

- [Object-level security (OLS)](https://learn.microsoft.com/fabric/security/service-admin-object-level-security)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/analysis-services/tmdl/tmdl-overview)
