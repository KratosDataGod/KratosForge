# Shortcut, copy or mirror: decide for five sources

Meridian Freight is assembling its analytics lakehouse from five sources: a partner's Delta tables, an operational orders database, carrier CSV exports on Amazon S3, finance's certified tables in another workspace, and weather history on Google Cloud Storage. The first draft copies everything with jobs and pipelines, and reviewers asked why five copies need maintaining.

## What you'll do

Record the method for each of five sources and the one or two settings that go with it.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the scenario's facts and the answers you record. Check my work reads it as data against rules taken from the Learn pages below; Run lists every setting so you can see what the checks read. Nothing connects to a service.

## Notes

- A shortcut is an object in OneLake that points to another location, inside or outside OneLake, like a symbolic link. Shortcuts remove edge copies and the latency of copying and staging, and stay in sync with the source (OneLake shortcuts).
- External targets include ADLS Gen2, Azure Blob Storage, Amazon S3 and S3-compatible storage, Google Cloud Storage, Dataverse, Iceberg, and OneDrive and SharePoint; internal targets include lakehouses, warehouses and KQL databases. When the target holds Delta tables, the lakehouse recognizes it as a table; in Tables, shortcuts go only at the top level.
- Through an internal shortcut OneLake uses the calling user's identity, so that user needs permission to read the target. Shortcut caching (Google Cloud Storage, S3, S3-compatible and gateway shortcuts) cuts egress costs; retention is 1 to 28 days and files over 1 GB aren't cached.
- Mirroring: simple, low-cost (free replication compute, storage free up to a limit, queries charged; Mirroring overview), CDC-based continuous replication of databases into a single read-only destination in OneLake, with fixed behaviour. Copy job: bulk, incremental (watermark-based, natively) and CDC copy with scheduling, table and column management and upsert, no pipeline to build. Copy activity in a pipeline: fully customizable and orchestrated with other activities (data movement decision guide).

## Common mistakes

- Copying data that you only read: a shortcut leaves one copy, in sync with its source.
- Using a shortcut where data must be reshaped: it reads files as they are, with no column mapping or upsert.
- Building a pipeline for a database the team only wants replicated for reporting: mirroring needs no schedule or table setup.
- Expecting to write to a mirrored database's tables in OneLake: the destination is read-only.
- Forgetting that a shortcut reader needs permission on the target, not just on the lakehouse holding the shortcut.

## What this run proves

- Your method for each source and the settings it depends on (where a table shortcut lives, who is authorized, whether the destination is writable, caching) match the OneLake shortcuts page and the data movement decision guide, checked against a model on this PC.

## What it doesn't prove

- That any shortcut, mirrored database or copy job is created or runs: nothing connects here.
- Connections, credentials, gateways and the exact list of sources each method supports.
- Costs beyond what the notes say, and performance.

## Sources

- [OneLake shortcuts](https://learn.microsoft.com/en-us/fabric/onelake/onelake-shortcuts)
- [Data movement strategy decision guide](https://learn.microsoft.com/en-us/fabric/data-factory/decision-guide-data-movement)
- [Mirroring in Fabric](https://learn.microsoft.com/en-us/fabric/mirroring/overview)
