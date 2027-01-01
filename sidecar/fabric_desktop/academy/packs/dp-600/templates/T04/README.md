# T04 Customer analytics semantic model

Objective 3.1.2 (Implement a star schema for a semantic model). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

A customer star schema with a type 2 slowly changing dimension:

- **Customer** (dimension): one row per version of a customer. Segment is tracked as type 2. When a customer moves segment, the load process ends the current row and adds a new one, so past sales keep the segment they had at the time.
- **Sales** (fact): one row per order. Its CustomerKey points at the version that was valid on the order date.
- **Date** (dimension): one row per day for 2025.

How the type 2 columns follow the star schema guidance on Microsoft Learn:

- **CustomerKey** is the surrogate key. It's unique per version and is the "one" side of the relationship to Sales. The business key can't be the key here, because it repeats once per version.
- **CustomerID** is the business key from the source system. It's the same for every version of one customer.
- **ValidFrom** and **ValidTo** set the date range of each version. The current version ends on 9999-12-31.
- **IsCurrent** is true only for the current version, so reports can filter to today's customers.
- **Customer Version** is a readable label such as `Harbor Goods (2025-06-01 to Current)`. The **Customer Versions** hierarchy drills from customer to version.
- **Current Segment** is a type 1 column (always the latest value). Group by it to see all of a customer's history under today's segment. Group by **Segment** to see each sale under the segment it had when it happened.

Power Query can't detect changes and keep versions, so the versions must come from a data warehouse or another load process. The sample rows stand in for that output.

The measures:

- **Sales Amount** sums the order amounts.
- **Customers** is `CALCULATE(DISTINCTCOUNT(Customer[CustomerID]), Sales)`. It counts the business key, so Harbor Goods counts once even though it has two versions. Counting CustomerKey would count versions, not customers, and give 6 in the sample instead of 4. Passing Sales as a filter keeps only customers who bought in the current context.
- **New Customers** counts customers who bought in the period and whose first purchase ever falls in the period. ALLEXCEPT keeps the customer and ignores segment and version filters, so moving segment doesn't make a customer new again.
- **Sales per Customer** is Sales Amount divided by Customers (DIVIDE, so no customers gives blank, not an error).

## Sample totals to check

Six versions of four customers. Harbor Goods moved from Retail to Wholesale on 2025-06-01. Pine Outfitters moved from Retail to Online on 2025-09-01.

| Order | Date | Version (key) | Segment then | Amount |
| --- | --- | --- | --- | --- |
| SO-2001 | 2025-02-10 | Harbor Goods (1) | Retail | 300 |
| SO-2002 | 2025-03-05 | Lumen Supply (3) | Wholesale | 500 |
| SO-2003 | 2025-04-12 | Pine Outfitters (4) | Retail | 200 |
| SO-2004 | 2025-07-08 | Harbor Goods (2) | Wholesale | 400 |
| SO-2005 | 2025-08-20 | Lumen Supply (3) | Wholesale | 250 |
| SO-2006 | 2025-10-02 | Pine Outfitters (5) | Online | 150 |
| SO-2007 | 2025-11-15 | Cobalt Market (6) | Online | 350 |

| Slice | Sales Amount | Customers | Sales per Customer |
| --- | --- | --- | --- |
| Total 2025 | 2,150.00 | 4 | 537.50 |
| Segment = Retail | 500.00 | 2 | 250.00 |
| Segment = Wholesale | 1,150.00 | 2 | 575.00 |
| Segment = Online | 500.00 | 2 | 250.00 |
| Current Segment = Wholesale | 1,450.00 | 2 | 725.00 |
| Current Segment = Online | 700.00 | 2 | 350.00 |

The Segment rows add up to 6 customers but the total is 4. Harbor Goods and Pine Outfitters each bought in two segments, and a distinct count is never additive. The Current Segment rows add up to 4, because each customer has one current segment.

New Customers by month: Feb 1 (Harbor Goods), Mar 1 (Lumen Supply), Apr 1 (Pine Outfitters), Nov 1 (Cobalt Market). July, August and October have sales but 0 new customers. The year shows 4.

## Files

- `tables/Customer.tmdl`, `tables/Sales.tmdl`, `tables/Date.tmdl`
- `relationships.tmdl`

## Next steps when you adapt it

- Swap each partition's sample rows for your source. Load Customer from a type 2 table that your warehouse or lakehouse maintains.
- Make sure the fact load looks up CustomerKey by order date, so each sale points at the right version.
- Mark Date as the date table in Power BI Desktop.
- Tell report authors when to use Segment and when to use Current Segment.

## Sources

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema)
- [Slowly changing dimension type 2](https://learn.microsoft.com/en-us/fabric/data-factory/slowly-changing-dimension-type-two)
- [DISTINCTCOUNT](https://learn.microsoft.com/en-us/dax/distinctcount-function-dax)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
