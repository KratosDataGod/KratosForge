# T01 Enterprise sales semantic model

Objectives 3.1.2 (Implement a star schema for a semantic model) and 3.1.3 (Implement relationships). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

A small star schema with sample rows, ready to grow into a real model:

- **Sales** (fact): one row per order line. Keys, the order number and numeric columns only. The order number stays on the fact as a degenerate dimension, because it's the only order attribute reports filter by.
- **Date**, **Product**, **Customer**, **Store** (dimensions): each with a single unique key on the "one" side of a one-to-many relationship to Sales.
- **Product** is flattened from product, subcategory and category, so the Product Hierarchy spans all three levels. A hierarchy can only use columns from one table.
- Product and Customer have an Unknown member (key 0), so a sales row with a missing key still has a row to relate to.
- Five measures in display folders: Sales Amount, Total Cost, Margin, Margin % (DIVIDE, so no sales gives blank, not an error) and Order Count.
- Key columns and the numeric fact columns are hidden, so reports summarize through the measures.
- Every relationship filters in one direction, from dimension to fact.

## Sample totals to check

| Measure | Expected |
| --- | --- |
| Sales Amount | 680.00 |
| Total Cost | 425.00 |
| Margin | 255.00 |
| Margin % | 37.5% |
| Order Count | 3 |

SO-1003 has an unknown product and customer, so it appears under Unknown.

## Files

- `tables/Sales.tmdl`, `tables/Date.tmdl`, `tables/Product.tmdl`, `tables/Customer.tmdl`, `tables/Store.tmdl`
- `relationships.tmdl`

## Next steps when you adapt it

- Swap each partition's sample rows for your source (a lakehouse or warehouse table).
- Mark Date as the date table in Power BI Desktop.
- Document the model with T37 and assess it with T41.

## Sources

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema)
- [Model relationships in Power BI Desktop](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-relationships-understand)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
