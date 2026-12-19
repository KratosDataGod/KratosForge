# KQL: where, summarize and bin over sensor events

Tidewater Pumps streams pump sensor readings into an eventhouse. The on-call engineer writes KQL to count alarms per hour and average pressure per pump, but some counts look short and one average looks wrong. You review the queries before they go on the operations dashboard.

## What you'll do

Filter, group and aggregate event data with KQL: case-sensitive and term-based string filters, summarize with and without group keys, bin() for time buckets, and how nulls and empty bins behave.

## Notes

- `==` is case-sensitive and `=~` isn't. Operators with an `_cs` suffix are case-sensitive ([string operators](https://learn.microsoft.com/en-us/kusto/query/datatypes-string-operators)).
- `has` matches whole terms (runs of letters and digits), using the term index; `contains` matches any substring and scans. So `"PumpValveStuck" has "Valve"` is false but `contains "Valve"` is true ([string operators](https://learn.microsoft.com/en-us/kusto/query/datatypes-string-operators)).
- `summarize` gives one row per distinct combination of `by` values; with no `by`, one row. On empty input, no `by` still gives one row (count() is 0); with `by` there are no rows ([summarize](https://learn.microsoft.com/en-us/kusto/query/summarize-operator)).
- Automatic hourly bins for datetime are no longer supported: write `by bin(Timestamp, 1h)` ([summarize](https://learn.microsoft.com/en-us/kusto/query/summarize-operator)). `bin()` rounds down to a multiple of the bin size, so a 1d bin gives midnight ([bin](https://learn.microsoft.com/en-us/kusto/query/bin-function)).
- Bins with no rows don't appear in the output. To show every hour, pad the table, for example with `union` of a `range` expanded by `mv-expand` ([bin](https://learn.microsoft.com/en-us/kusto/query/bin-function)).
- `avg()` and `sum()` ignore nulls ([summarize](https://learn.microsoft.com/en-us/kusto/query/summarize-operator)).

## Common mistakes

- Filtering with `==` on a column whose values come in mixed case.
- Using `has` to find part of a longer word.
- Reading a missing hour in a binned count as an outage of the query, when no rows simply means no bin.
- Expecting null readings to count as zero in an average.

## What this run proves

- KNOWLEDGE ONLY: you can predict what each KQL filter and aggregation returns, and pick the query that answers the question, with the reason and source page shown afterwards.

## What it doesn't prove

- That you can run KQL: nothing runs here. An eventhouse or KQL database needs Fabric (Cloud required).
- Query performance on a real eventhouse.

## Sources

- [String operators](https://learn.microsoft.com/en-us/kusto/query/datatypes-string-operators)
- [summarize operator](https://learn.microsoft.com/en-us/kusto/query/summarize-operator)
- [bin()](https://learn.microsoft.com/en-us/kusto/query/bin-function)
