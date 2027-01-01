# T49 Composite model with aggregations

Objective 3.1.7 (Choose a storage mode). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

A composite model with a user-defined aggregation table. Every table reads one SQL source, set once in `expressions.tmdl` as SqlSource. The server and database are placeholders (your-server.database.windows.net and your-database).

| Table | Storage mode | Role |
| --- | --- | --- |
| Sales | DirectQuery | Detail fact, one row per order line |
| Sales Agg | Import | Hidden aggregation table, one row per order date and product |
| Date | Dual | Dimension |
| Product | Dual | Dimension |
| Customer | Dual | Dimension |

- Sales has four measures: Sales Amount, Total Quantity, Sales Lines (COUNTROWS) and Average Line Amount (DIVIDE).
- Sales Agg groups the detail rows by OrderDate and ProductKey in Power Query at refresh. You can also point it at a summary table or view in the source.
- Each Sales Agg column carries an `alternateOf` block that maps it to the detail table. The Manage aggregations dialog in Power BI Desktop shows the same mappings. The two groupBy rows are optional here because Date and Product reach Sales Agg through relationships. Learn says groupBy mappings are optional when relationships cover them, except for distinct counts. They also make the mapping easy to read.

| Sales Agg column | Summarization | Detail |
| --- | --- | --- |
| OrderDate | groupBy | Sales.OrderDate |
| ProductKey | groupBy | Sales.ProductKey |
| Quantity | sum | Sales.Quantity |
| SalesAmount | sum | Sales.SalesAmount |
| SalesLineCount | count | Sales (count table rows) |

### Rules this model follows

- The detail table must use DirectQuery storage mode, not Import. Sales is DirectQuery.
- Aggregation tables are hidden. Report users query Sales, and the engine answers from Sales Agg when it can.
- Each aggregation column has the same data type as its detail column. Count is the exception, and it needs an integer column.
- No chained aggregations. Sales Agg maps to Sales, never to another aggregation table.
- The dimensions are Dual. Aggregation hits based on relationships need regular relationships. Import to Dual and DirectQuery to Dual from one source are both regular, so all five relationships here are regular. A Dual table acts as Import when a query is answered from Sales Agg and as DirectQuery when it goes to Sales.
- `alternateSourcePrecedence: 10` sets the precedence. With more than one aggregation table, the engine considers the one with the higher precedence first. With one table it changes nothing, but it's ready for a second one.

### Which queries use the aggregation

Sales Agg covers OrderDate and ProductKey, and Date and Product filter it through relationships. So these use it:

- Sales Amount, Total Quantity or Sales Lines by Year, Month, Date, Category or Product.
- Average Line Amount at the same grain, because it's a SUM divided by a COUNTROWS and both are mapped.

These go to Sales in DirectQuery:

- Anything grouped or filtered by Customer, because Sales Agg has no customer column.
- Anything at order line grain.

To see a hit or a miss, trace Power BI Desktop with SQL Server Profiler. The Aggregate Table Rewrite Query event shows whether a subquery used Sales Agg.

### Keep the cache in sync

Sales Agg and the Dual tables hold a cached copy. Sales doesn't. If the source changes between refreshes, a query answered from the cache can differ from one sent to the source. Refresh on a schedule that matches how fresh the numbers need to be.

### Row-level security

Put RLS filters on a table that filters both Sales and Sales Agg, such as Date or Product. A filter on Customer only reaches Sales, so those users miss the aggregation. A filter on Sales Agg alone isn't allowed.

## Sample totals to check

There are none. Every table reads the placeholder SQL source, so nothing loads until you connect a real one. Once it's connected, Sales Amount by Year should match a SUM of SalesAmount grouped by year in the source.

## Files

- `expressions.tmdl`
- `tables/Sales.tmdl`, `tables/Sales Agg.tmdl`, `tables/Date.tmdl`, `tables/Product.tmdl`, `tables/Customer.tmdl`
- `relationships.tmdl`

## Next steps when you adapt it

- Point SqlSource at your server and database, and the table names (dbo.FactSales, dbo.DimDate, dbo.DimProduct, dbo.DimCustomer) at yours.
- Open the project in Power BI Desktop and check Manage aggregations on Sales Agg. It should list the five mappings above.
- Learn doesn't show alternateOf in TMDL form. These blocks follow the TOM property names (Column.AlternateOf). If Power BI Desktop reports an error on Sales Agg, remove the alternateOf blocks and set the same mappings in Manage aggregations.
- Pick the aggregation grain from the queries your reports send most often.
- Keep a count table rows mapping. Power BI can send COUNTROWS queries that nobody wrote, such as the row counts in a filter list.
- See T05 for a composite model where the DirectQuery table sits in its own source group.

## Sources

- [User-defined aggregations](https://learn.microsoft.com/en-us/power-bi/transform-model/aggregations-advanced)
- [Use composite models in Power BI](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-composite-models)
- [Table storage mode in Power BI semantic models](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-storage-mode)
- [Model relationships in Power BI Desktop](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-relationships-understand)
- [Column.AlternateOf property](https://learn.microsoft.com/en-us/dotnet/api/microsoft.analysisservices.tabular.column.alternateof)
- [SummarizationType enum](https://learn.microsoft.com/en-us/dotnet/api/microsoft.analysisservices.tabular.summarizationtype)
- [Table.AlternateSourcePrecedence property](https://learn.microsoft.com/en-us/dotnet/api/microsoft.analysisservices.tabular.table.alternatesourceprecedence)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
