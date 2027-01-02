# Build a .pbids file for a SQL analytics endpoint

Harbor Outfitters' analysts keep building new reports on the gold lakehouse, and each one types the connection by hand. You'll give them Harbor Gold.pbids. The old Harbor Legacy.pbids points at the retired on-premises warehouse; leave it alone. The gold data is large and changes through the day, so reports should query it live rather than import a copy.

## What you'll do

Write a Power BI data source file that opens Power BI Desktop already connected to one source, in the storage mode the team needs.

## What the change set must hold

- A new file, Harbor Gold.pbids, version 0.1, with exactly one connection.
- Protocol tds, server x6eps4xrq2xudenlfv6naeo3i4-abcdefgh.datawarehouse.fabric.microsoft.com, database LH_Gold.
- Mode DirectQuery, so nobody is asked to pick one.

## How it runs here

Your answer is a change set: a file section for each new or changed file in the model's definition. Run applies it to the project and lists the tables, columns, measures, relationships and roles as they read. Check my work applies it again and checks the definition. Nothing in it runs: DAX and M are read as text, and no data is loaded.

## What this run proves

- Your change set adds Harbor Gold.pbids as version 0.1 with exactly one tds connection to the gold server and the LH_Gold database in DirectQuery mode, and leaves Harbor Legacy.pbids unchanged, read on this PC.

## What it doesn't prove

- Query results. No DAX ran, no data loaded and no Power BI engine was used, so the lab checks the definition, not the numbers it would give.
- That Power BI Desktop opens the project. The files were read with KratosForge's own TMDL reader, not Microsoft's libraries.
- That the server name reaches a real endpoint, or that you can sign in to it. Nothing connects.
- Opening the file in Power BI Desktop.

## Read on Microsoft Learn

- [Data sources in Power BI Desktop (PBIDS files)](https://learn.microsoft.com/power-bi/connect-data/desktop-data-sources)
