# T45 .pbids data source file

Objective 1.2.6 (reusable assets: .pbit, .pbids and shared semantic models). Native local: two example files and a guide. Nothing connects to a data source here.

A .pbids file is a Power BI data source file. When an author opens it, Power BI Desktop asks for credentials, connects to the source the file names, and opens the Navigator so the author picks tables. It helps new report authors start from the right source.

## Files here

- `sql-server-import.pbids`: a SQL Server database with `"mode": "Import"` set, so Desktop doesn't ask for the mode.
- `folder.pbids`: a folder source with no `mode`, so Desktop asks the author to choose Import or DirectQuery.

Replace the placeholder values before you share a file.

## What a .pbids file holds and doesn't

- One data source only. More than one connection in a file is an error.
- `mode` is optional: `Import` or `DirectQuery`. If it's missing or null, Desktop asks.
- No authentication details, and no table or schema information.
- It supports the connections Power BI Desktop supports, except Wiki URLs, Live Connect and Blank Query.

## Easiest way to make one

In a .pbix already connected to the source: File > Options and settings > Data source settings, pick the source, then Export PBIDS. Edit it in a text editor afterwards if you want to set `mode`.

## Check before you share

- [ ] Exactly one entry under `connections`.
- [ ] No user names, passwords or keys anywhere in the file.
- [ ] `mode` set if the author shouldn't choose.

## Sources

- [Get data in Power BI Desktop: Use PBIDS files to get data](https://learn.microsoft.com/en-us/power-bi/connect-data/desktop-data-sources)
