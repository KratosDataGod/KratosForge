# KQL: join and choose the right render

Tidewater Pumps keeps a small Pumps table (one row per pump with its site) and a large Alarms table. The operations lead wants alarms with their site, pumps that never alarmed, and charts for the morning meeting. The first join drops alarms, and one chart comes out blank.

## What you'll do

Combine event tables with KQL join, knowing the default innerunique flavour and when to use inner, leftouter or leftanti, and pick a render visualization that fits the result.

## Notes

- `join` without `kind` uses `innerunique`: it removes duplicate keys from the left side, keeping one row per key, then does an inner join ([innerunique](https://learn.microsoft.com/en-us/kusto/query/join-innerunique)).
- `inner` keeps every matching row from both sides. `leftouter` keeps all left rows. `leftanti` returns left rows with no match. `leftsemi` returns left rows that match, with left columns only ([join](https://learn.microsoft.com/en-us/kusto/query/join-operator)).
- Match differently named columns with `on $left.A == $right.B`. If one table is always smaller, put it on the left for best performance ([join](https://learn.microsoft.com/en-us/kusto/query/join-operator)).
- `render` must be the last operator and doesn't change the data. `timechart` is a line graph whose first column must be datetime. `piechart` takes a colour column then a numeric one. `columnchart` is like `barchart` with vertical strips ([render](https://learn.microsoft.com/en-us/kusto/query/render-operator)).

## Common mistakes

- Leaving out `kind` and losing duplicate left rows to the innerunique default.
- Using an inner join to find rows that have no match.
- Putting `render` before another operator.
- Drawing a timechart from a result whose first column isn't a datetime.

## What this run proves

- KNOWLEDGE ONLY: you can pick the join flavour, join condition and render visualization each request needs, with the reason and source page shown afterwards.

## What it doesn't prove

- That you can run KQL or draw the charts: nothing runs here. An eventhouse or KQL database needs Fabric (Cloud required).
- How a particular dashboard or user agent draws a visualization.

## Sources

- [join operator](https://learn.microsoft.com/en-us/kusto/query/join-operator)
- [innerunique join](https://learn.microsoft.com/en-us/kusto/query/join-innerunique)
- [render operator](https://learn.microsoft.com/en-us/kusto/query/render-operator)
