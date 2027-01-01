# T46 Incremental refresh policy

Objective 3.2.5 (Implement incremental refresh for semantic models). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge. You author the policy locally. The refresh itself, and the partitions it builds, happen in the Power BI service.

## What's in it

- `expressions.tmdl`: the two Power Query parameters **RangeStart** and **RangeEnd**. The names are reserved and case-sensitive, and both must be the Date/Time type. Each is marked as a parameter with `meta [IsParameterQuery=true, Type="DateTime", IsParameterQueryRequired=true]`.
- `tables/Sales.tmdl`: a Sales table whose partition query filters `[OrderDate] >= RangeStart and [OrderDate] < RangeEnd`. The equal sign is on RangeStart only. With an equal sign on both, a row on a boundary could land in two partitions and be loaded twice.
- A `refreshPolicy` block on Sales:
  - `policyType: basic`
  - Store (rolling window): 3 years (`rollingWindowGranularity: year`, `rollingWindowPeriods: 3`)
  - Refresh: the last 10 days (`incrementalGranularity: day`, `incrementalPeriods: 10`)
  - `sourceExpression`: the same filtered query the partition uses
- Measures Sales Amount and Order Count.

## How it plays out

1. In Power BI Desktop the parameter values keep the local load small. Here they load only December 2026.
2. You publish the model. It arrives with a single partition.
3. On the first refresh in the service, the service creates the historical and incremental partitions from the policy. It sets RangeStart and RangeEnd itself for each partition. That first refresh loads the whole store period, so it can take a while.
4. Later refreshes reload only the last 10 days. Old partitions are merged and dropped as the window rolls forward.

## Sample totals to check

What Power BI Desktop loads with RangeStart 2026-12-01 00:00 and RangeEnd 2027-01-01 00:00:

| Order | OrderDate | Amount | Loaded? |
| --- | --- | --- | --- |
| SO-2001 | 2026-11-28 10:00 | 120.00 | No, before RangeStart |
| SO-2002 | 2026-12-01 00:00 | 200.00 | Yes, equal to RangeStart |
| SO-2003 | 2026-12-15 14:30 | 75.50 | Yes |
| SO-2004 | 2026-12-31 23:59 | 50.00 | Yes |
| SO-2005 | 2027-01-01 00:00 | 300.00 | No, equal to RangeEnd |

| Measure | Expected |
| --- | --- |
| Sales Amount | 325.50 |
| Order Count | 3 |

## Things to know

- Query folding matters. The filter on RangeStart and RangeEnd has to reach the source in one query, or each partition reads the whole table and the policy loses its point. A SQL source like the one in Next steps folds. The sample `#table` here doesn't, and it's only for checking the filter logic.
- The partition column must be Date/Time. For an integer date key like 20261201, add a function that converts the parameters to that form.
- Pick a column that doesn't change once a row is written, such as the order date. Don't partition on a last-modified date.
- When several tables have policies, they all use the same RangeStart and RangeEnd parameters.
- An import policy needs compatibility level 1550 or higher. A model saved by a current Power BI Desktop already meets it.
- After the first publish, publishing again from Desktop drops the partitions and their data. For later schema changes on Premium, use the XMLA endpoint with a metadata-only deployment.
- Refreshes in the service use UTC unless you set a time zone in the refresh settings.

## Files

- `expressions.tmdl`
- `tables/Sales.tmdl`

## Next steps when you adapt it

- Point the partition query and the `sourceExpression` at your source, for example `Sql.Database("your-server.database.windows.net", "your-database")`, keeping the two filter conditions.
- Set RangeStart and RangeEnd to a short recent window so Desktop loads a few thousand rows at most.
- Open the table's Incremental refresh dialog in Desktop to check the policy and any query folding warning.
- Publish, then run the first refresh by hand so you can watch it.

## Sources

- [Incremental refresh and real-time data for semantic models](https://learn.microsoft.com/en-us/power-bi/connect-data/incremental-refresh-overview)
- [Configure incremental refresh and real-time data](https://learn.microsoft.com/en-us/power-bi/connect-data/incremental-refresh-configure)
- [Advanced incremental refresh with the XMLA endpoint](https://learn.microsoft.com/en-us/power-bi/connect-data/incremental-refresh-xmla)
- [Troubleshoot incremental refresh and real-time data](https://learn.microsoft.com/en-us/power-bi/connect-data/incremental-refresh-troubleshoot)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
