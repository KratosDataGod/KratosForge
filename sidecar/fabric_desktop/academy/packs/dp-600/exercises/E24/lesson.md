# Write the TMSL refresh command for two partitions

Two months of a store's sales were corrected in the source this morning. Refreshing the Retail Sales model from the service would reload every month of Sales, which takes hours, and the dashboard needs the corrected numbers at lunchtime. You'll send one TMSL refresh command over the XMLA endpoint that reloads only October and November and leaves the model ready to query.

## What you'll do

Write the XMLA connection string for a workspace and a TMSL refresh command that reloads exactly two partitions of a semantic model's table with the right refresh type, and say how such a refresh differs from a scheduled one.

## What to know

- **Address.** `powerbi://api.powerbi.com/v1.0/[tenant name]/[workspace name]`. In your home tenant use `myorg`; URI-encode the workspace name (a space becomes `%20`). Over the endpoint each semantic model is a database.
- **Command.** A TMSL refresh is `{"refresh": {"type": "...", "objects": [ ... ]}}`. An object can be a database `{"database"}`, a table `{"database", "table"}` or a partition `{"database", "table", "partition"}`; list as many as you need.
- **Types.** `full`: refresh data and recalculate all dependents. `dataOnly`: refresh data and clear dependents. `calculate`: recalculate only if needed, no data. `automatic`: refresh only objects not in the Ready state. `add` (partitions): append data. `clearValues`, `defragment`: housekeeping.
- Objects in one refresh run **in parallel** unless you throttle them with a Sequence command.
- XMLA refreshes aren't limited to 48 a day or by the scheduled refresh timeout, let you refresh single partitions, and don't refresh dashboard tile caches.

## How it runs here

This lab is a simulation of service behaviour, not Fabric or Power BI. settings.json holds the situation (facts, needs) and the settings you choose; fields you fill start as null or empty. Check my work reads the document as data against a model built from the Microsoft Learn pages below; Run lists every setting so you can see what the checks read. Any document that ends in the right settings passes, whatever order you write them in.

## Common mistakes

- Refreshing the whole table or model when two partitions changed.
- Choosing dataOnly and leaving calculated columns and relationships to recalculate later.
- Choosing add for corrected data, which appends duplicates.
- Choosing automatic, which skips partitions already in the Ready state.
- Putting the workspace name in database, or leaving spaces unencoded in the address.

## In practice

Keep refresh scripts in source control next to the model, name partitions so a script can target them without guessing, and remember the dashboard's tiles update when someone opens the report, not when the XMLA refresh finishes.

## What this run proves

- Simulation of service behaviour: your connection string, the refresh type and the exact partitions in your TMSL command, and your answers about XMLA refreshes match the TMSL refresh command and XMLA endpoint pages on Microsoft Learn, checked as data on this PC.

## What it doesn't prove

- That the command runs: nothing connects to an XMLA endpoint and no model is refreshed here, so a TMSL syntax error a server would report beyond these fields isn't caught.
- Sequence commands, maxParallelism and incremental refresh policy parameters (applyRefreshPolicy, effectiveDate).
- How long the refresh takes or how much memory it needs on a capacity.

## Sources

- [Refresh command (TMSL)](https://learn.microsoft.com/analysis-services/tmsl/refresh-command-tmsl): the command's shape, the refresh types, database/table/partition objects, and parallel execution
- [Semantic model connectivity with the XMLA endpoint](https://learn.microsoft.com/fabric/enterprise/powerbi/service-premium-connect-tools): the workspace connection string, and how XMLA refreshes differ from scheduled refreshes
