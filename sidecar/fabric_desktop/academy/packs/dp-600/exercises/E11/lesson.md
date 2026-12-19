# Security design matrix for a regional retailer

A regional retailer is rolling out the Retail Sales semantic model through an app. Regional managers must see only their region, the head of retail sees everything, North analysts build their own reports but stay inside the North, and the BI team maintains the model. The directory has both security groups and Microsoft 365 groups with similar names. Security wants the design on one page before anything is set.

## What you'll do

Design the access matrix for one semantic model: workspace role, item permissions, row-level security role and the right kind of group for each of five personas, and predict how overlapping and missing RLS roles behave.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the situation and the settings you choose. Check my work reads it as data against rules taken from the Microsoft Learn pages below; Run lists every setting so you can see what the checks read. Nothing is set in any workspace.

## What this run proves

- Simulation of service behaviour: your matrix gives each persona the least workspace role and item permissions for their work, keeps every reader and builder inside an RLS role with a supported group type, gives the head of retail an unfiltered role, and your answers on overlapping and missing roles follow the row-level security, workspace roles and Build pages, checked against a model on this PC.

## What it doesn't prove

- That any role, permission or RLS membership exists in the service: nothing is set here.
- The DAX filter expressions, which are given; writing and testing them is in E05, E06 and E10.
- Object-level and column-level security, and how an app's audiences are set up.
- Licences and capacity for app readers and report authors.

## Sources

- [Row-level security (RLS) with Power BI](https://learn.microsoft.com/en-us/fabric/security/service-admin-row-level-security)
- [Workspace roles (Power BI)](https://learn.microsoft.com/en-us/power-bi/collaborate-share/service-roles-new-workspaces)
- [Build permission for shared semantic models](https://learn.microsoft.com/en-us/power-bi/connect-data/service-datasets-build-permissions)
