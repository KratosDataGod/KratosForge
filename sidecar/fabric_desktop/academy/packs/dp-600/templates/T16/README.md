# T16 Gross margin

Objective 3.1.4 (Write calculations that use DAX variables and functions, such as iterators, table filtering, windowing and information functions). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

Gross margin and margin % measures, plus the average-of-ratios trap shown side by side so you can see the totals differ.

- **Sales** (fact): one row per order line with Quantity, Unit Price and Unit Cost. Six lines in Q1 2026.
- **Product** (dimension): Bike, Helmet and Lights in two categories.
- **Date**: every day of 2026.
- Measures in the Gross margin display folder:
  - **Revenue** and **Cost** use SUMX to multiply quantity by price or cost on each line, then sum. A sum of prices times a sum of quantities would give a wrong number.
  - **Gross Margin** is Revenue minus Cost.
  - **Gross Margin %** is Gross Margin divided by Revenue with DIVIDE. It's weighted by revenue. A variable holds Revenue so it's evaluated once.
  - **Gross Margin % (Average of Lines)** is the trap. AVERAGEX works out each line's own margin % and averages them. A 15.00 line counts as much as a 2,000.00 line.
  - **Gross Margin % (Average of Products)** is the same trap one level up. AVERAGEX averages each product's margin %.
- All numeric columns are hidden, so reports go through the measures.

## Why the two numbers differ

On a single line or a single product, the weighted and averaged values can match. As soon as a total holds rows of different sizes, they part. Margin % is a ratio, and the margin % of a total is total margin over total revenue. It isn't the average of the parts. Finance teams expect the weighted number. Keep the trap measures only to show the difference, then delete them.

## Sample totals to check

Table with Product on rows:

| Product | Revenue | Cost | Gross Margin | Gross Margin % | Average of Lines | Average of Products |
| --- | --- | --- | --- | --- | --- | --- |
| Bike | 3,480.00 | 2,660.00 | 820.00 | 23.6% | 25.0% | 23.6% |
| Helmet | 600.00 | 260.00 | 340.00 | 56.7% | 55.0% | 56.7% |
| Lights | 300.00 | 180.00 | 120.00 | 40.0% | 40.0% | 40.0% |
| Total | 4,380.00 | 3,100.00 | 1,280.00 | 29.2% | 37.5% | 40.1% |

Table with Month on rows:

| Month | Revenue | Cost | Gross Margin | Gross Margin % | Average of Lines |
| --- | --- | --- | --- | --- | --- |
| Jan | 1,400.00 | 860.00 | 540.00 | 38.6% | 45.0% |
| Feb | 780.00 | 540.00 | 240.00 | 30.8% | 32.5% |
| Mar | 2,200.00 | 1,700.00 | 500.00 | 22.7% | 35.0% |

By Category, Accessories shows Revenue 900.00, Gross Margin 460.00, Gross Margin % 51.1%, Average of Lines 50.0% and Average of Products 48.3%.

How the numbers come out:

- The line margins, with quantity, unit price and unit cost, are 30% (2 Bikes, 500, 350), 60% (10 Helmets, 40, 16), 25% (1 Bike, 480, 360), 40% (20 Lights, 15, 9), 50% (5 Helmets, 40, 20) and 20% (4 Bikes, 500, 400).
- Their plain average is (30 + 60 + 25 + 40 + 50 + 20) / 6 = 37.5%.
- The weighted margin is 1,280 / 4,380 = 29.2%. The big Bike lines have the lowest margins, so the plain average overstates the margin by more than 8 points.
- The product average is (23.56% + 56.67% + 40.00%) / 3 = 40.1%.

## Files

- `tables/Sales.tmdl`, `tables/Product.tmdl`
- `tables/Date.tmdl`
- `relationships.tmdl`

## Next steps when you adapt it

- If your fact already stores line revenue and line cost, use SUM on those columns. The SUMX pattern is for when you only have quantity and unit values.
- Keep Gross Margin % weighted. Delete the two Average measures once you've seen the difference.
- Add margin by customer or region by adding those dimensions. The measures need no change.
- Mark Date as the date table in Power BI Desktop, and add time intelligence with T10.

## Sources

- [SUMX](https://learn.microsoft.com/en-us/dax/sumx-function-dax)
- [AVERAGEX](https://learn.microsoft.com/en-us/dax/averagex-function-dax)
- [DIVIDE function or divide operator](https://learn.microsoft.com/en-us/dax/best-practices/dax-divide-function-operator)
- [Use variables to improve your DAX formulas](https://learn.microsoft.com/en-us/dax/best-practices/dax-variables)
- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
