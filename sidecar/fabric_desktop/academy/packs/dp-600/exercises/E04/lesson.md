# Report readers can't see the visuals: find the missing permission

Ivy built the Weekly Field Sales report in the Field Reports workspace on the Sales Core semantic model, which the model team keeps in Sales Models. She published the Field Sales App to the field reps and shared a report link with them too. Monday morning the reps say the app won't open the report and the dashboard tiles are locked. Ivy can see everything.

## What you'll do

Diagnose why app users can't open a report whose semantic model is in another workspace, and fix it with the least item permission on the model, keeping row-level security in force.

## Symptom

The reps can't open the report in the app and tiles show as locked; Ivy, who has Read and Build on the model, sees everything.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the situation and the settings you choose. Check my work reads it as data against rules taken from the Microsoft Learn pages below; Run lists every setting so you can see what the checks read. Nothing is set in any workspace.

## What this run proves

- Simulation of service behaviour: your diagnosis names the missing model access, and your fix gives the readers Read on the semantic model and nothing more (no Build, Reshare, Write or role in the model's workspace) while they stay in the RLS role, as the cross-workspace semantic model, report sharing, Build and row-level security pages describe it, checked against a model on this PC.

## What it doesn't prove

- That anything is shared or opens in the service: nothing runs here and no error is reproduced.
- The exact message or rendering a reader sees; the pages describe reports that won't open and locked tiles.
- Licences and capacity for the readers, and the RLS rule's DAX filter itself.

## Sources

- [Use semantic models across workspaces](https://learn.microsoft.com/en-us/power-bi/connect-data/service-datasets-across-workspaces)
- [Share Power BI reports and dashboards](https://learn.microsoft.com/en-us/power-bi/collaborate-share/service-share-dashboards)
- [Build permission for shared semantic models](https://learn.microsoft.com/en-us/power-bi/connect-data/service-datasets-build-permissions)
- [Row-level security (RLS) with Power BI](https://learn.microsoft.com/en-us/fabric/security/service-admin-row-level-security)
- [Manage semantic model access permissions](https://learn.microsoft.com/en-us/power-bi/connect-data/service-datasets-manage-access-permissions)
