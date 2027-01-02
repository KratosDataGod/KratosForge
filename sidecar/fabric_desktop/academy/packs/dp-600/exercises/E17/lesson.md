# A .pbip that won't open: fix the definition files

A colleague renamed the semantic model folder from HarborSales.SemanticModel to Harbor.SemanticModel to match the report, and tidied definition.pbism in a text editor. Now Power BI Desktop won't open the project. The model itself wasn't touched.

## What you'll do

Find why a Power BI project won't open after its folders were renamed and a file was edited by hand, and fix the project files so every reference resolves.

## What the change set must hold

- The report's definition.pbir points at the semantic model folder that's really there, with a relative path.
- definition.pbism has a version that allows a TMDL definition folder (4.0 or later).
- The model's TMDL is unchanged and still reads.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## Before you start

- E16

## What this run proves

- Your change set makes the .pbip name a folder that exists, makes definition.pbir point by relative path at the .SemanticModel folder that's there, and gives definition.pbism a version, with the model's TMDL still reading, checked on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- Every rule Power BI Desktop applies when it opens a project, such as the 260-character path limit and file encoding.
- Whether the pbism version matches the definition format. The lab checks that there is a version, and the definition here is TMDL.

## Read on Microsoft Learn

- [Power BI Desktop projects (PBIP)](https://learn.microsoft.com/power-bi/developer/projects/projects-overview)
- [Power BI Desktop project report folder](https://learn.microsoft.com/power-bi/developer/projects/projects-report)
- [Power BI Desktop project semantic model folder](https://learn.microsoft.com/power-bi/developer/projects/projects-dataset)
