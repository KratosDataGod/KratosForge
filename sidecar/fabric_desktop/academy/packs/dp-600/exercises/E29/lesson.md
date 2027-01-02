# Connect to CSV, JSON and tab-separated files on this PC and profile them

A new analytics project starts from three exports a partner sent: customers as CSV, orders as JSON lines and stores as a tab-separated file. Before anything is loaded, the team wants a profile of each.

## What you'll do

Read three local sources with the right settings for each (a quoted CSV, newline-delimited JSON and a tab-separated file) and profile them: rows, columns, missing values, distinct keys and orders with no known customer.

## Background

A data connection is only right when its settings match the source: the delimiter, the quoting, the format and how empty values are read. A CSV with a quoted 'Portland, OR' needs a reader that respects quotes; a tab-separated file needs the tab delimiter, or every row is one column.

Profile before you load: count rows and columns, empty values and distinct keys, and check that references resolve. Power Query's column profile and the app's profiling show the same numbers.

## Steps

1. Read customers.csv, orders.json (one JSON object per line) and stores.tsv (tab-separated).
2. Count rows and columns, customers without an email and distinct customer ids.
3. Count orders whose customer_id is empty or isn't in customers, and write out/profile.json.

## What this run proves

- Your script ran on this PC, read the three files with the right settings and reported a correct profile of each.

## What it doesn't prove

- Fabric connections, gateways and their credentials, which are set up in the Fabric portal.
- Databases such as SQLite or SQL Server, which this exercise doesn't connect to.

## Microsoft Learn

- [Data sources in Power BI Desktop](https://learn.microsoft.com/power-bi/connect-data/desktop-data-sources)
- [Using the data profiling tools](https://learn.microsoft.com/power-query/data-profiling-tools)
