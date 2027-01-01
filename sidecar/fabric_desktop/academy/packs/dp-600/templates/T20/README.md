# T20 Dynamic ranking

Objective 3.1.4 (Write calculations that use DAX variables and functions, such as iterators, table filtering, windowing and information functions). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

A small sales model with eight products and two deliberate ties, plus these measures:

- **Rank Skip** and **Rank Dense** (RANKX folder): RANKX over `ALLSELECTED(Product[Product])`. So the rank follows slicers and filters on the page. SKIP gives 1, 2, 2, 4 after a tie. DENSE gives 1, 2, 2, 3.
- **Rank (RANK)** (RANK folder): the RANK window function with ORDERBY on Sales Amount. Ties default to SKIP.
- **Rank in Category (RANK)**: RANK with PARTITIONBY on Category, so the ranking restarts in each category. It uses DENSE.
- **Sales Top N** (Top N folder): sales for products ranked within the Top N value. Its total row sums only those products.
- **Sales with Others**: the Top N products plus one Others row that holds the sales of every other selected product. The total row shows all sales.
- **Top N** (table): a what-if style parameter table built with `GENERATESERIES(1, 8, 1)`. Its measure, Top N Value, reads the slicer with SELECTEDVALUE and falls back to 3.
- **Product Axis** (table): every product name plus Others, with no relationship. Sales with Others uses it as the row axis.

## Things to know

- **The total row.** RANKX at the total row ranks the grand total against single products, so it shows 1. `ISINSCOPE(Product[Product])` blanks it. RANK already returns blank on total rows. The rank measures keep the ISINSCOPE test anyway, so the intent is clear.
- **Ties at the Top N cutoff.** TOPN returns every row tied at the Nth place, so it can return more than N rows. Sales Top N filters rows on Rank Skip <= N and uses TOPN for the total. Both keep ties, so they agree. Top 2 shows three products here.
- **RANKX and decimals.** Learn warns that RANKX compares Decimal Number values as floating point, so near-equal values may not tie. The Amount column uses Fixed Decimal (Currency.Type in M). Round first if your values are floating point.
- **RANKX blanks.** RANKX treats a blank as 0. A product with no sales in the selection still gets a rank in RANKX. Filter it out or wrap the measure in an ISBLANK test if that matters.
- **RANK and the current row.** RANK finds the current row from the columns of its relation. Rank (RANK) needs Product on rows. Rank in Category (RANK) needs Category and Product on rows, because PARTITIONBY reads the current category.
- **Others needs its own axis.** A product table has no Others row. The Product Axis table adds one. Put `'Product Axis'[Product]` on rows with Sales with Others. Products outside the Top N show blank, so the visual hides them.
- Sales Top N is for a visual with Product alone on rows. Under a Category subtotal the Top N set is picked inside that category, which is rarely what you want.

## Sample totals to check

Product totals are Alpine Tent 500, Bike Helmet 300, Camp Stove 300, Day Pack 200, Energy Bar 150, Fleece 150, Glove Liner 100 and Headlamp 50. Total sales are 1,750.00.

Table with Product on rows and no filters:

| Product | Sales Amount | Rank Skip | Rank Dense | Rank (RANK) | Sales Top N (N = 3) |
| --- | --- | --- | --- | --- | --- |
| Alpine Tent | 500.00 | 1 | 1 | 1 | 500.00 |
| Bike Helmet | 300.00 | 2 | 2 | 2 | 300.00 |
| Camp Stove | 300.00 | 2 | 2 | 2 | 300.00 |
| Day Pack | 200.00 | 4 | 3 | 4 | (blank) |
| Energy Bar | 150.00 | 5 | 4 | 5 | (blank) |
| Fleece | 150.00 | 5 | 4 | 5 | (blank) |
| Glove Liner | 100.00 | 7 | 5 | 7 | (blank) |
| Headlamp | 50.00 | 8 | 6 | 8 | (blank) |
| Total | 1,750.00 | (blank) | (blank) | (blank) | 1,100.00 |

Matrix with Category and Product on rows:

| Category | Sales Amount | Rank in Category (RANK) by product |
| --- | --- | --- |
| Camping | 1,050.00 | Alpine Tent 1, Camp Stove 2, Day Pack 3, Headlamp 4 |
| Trail | 700.00 | Bike Helmet 1, Energy Bar 2, Fleece 2, Glove Liner 3 |

Sales with Others by Top N value, with Product Axis on rows:

| Top N | Rows shown | Top N sales | Others | Total |
| --- | --- | --- | --- | --- |
| 1 | Alpine Tent, Others | 500.00 | 1,250.00 | 1,750.00 |
| 2 | Alpine Tent, Bike Helmet, Camp Stove, Others | 1,100.00 | 650.00 | 1,750.00 |
| 3 (default) | Alpine Tent, Bike Helmet, Camp Stove, Others | 1,100.00 | 650.00 | 1,750.00 |
| 5 | six products (Fleece and Energy Bar tie at 5), Others | 1,600.00 | 150.00 | 1,750.00 |
| 8 | all eight products (Others is blank) | 1,750.00 | (blank) | 1,750.00 |

With a slicer on Category = Trail, ALLSELECTED keeps only the four Trail products:

| Product | Sales Amount | Rank Skip | Rank Dense |
| --- | --- | --- | --- |
| Bike Helmet | 300.00 | 1 | 1 |
| Energy Bar | 150.00 | 2 | 2 |
| Fleece | 150.00 | 2 | 2 |
| Glove Liner | 100.00 | 4 | 3 |

Sales Top N at N = 3 is then 600.00 at the total, and the Others row of Sales with Others is 100.00.

## Files

- `tables/Sales.tmdl` (all ranking and Top N measures)
- `tables/Product.tmdl`, `tables/Date.tmdl`
- `tables/Top N.tmdl`, `tables/Product Axis.tmdl`
- `relationships.tmdl`

## Next steps when you adapt it

- Change `Product[Product]` to the column you rank. Keep ALLSELECTED if the rank should follow slicers. Use ALL if it should ignore them.
- Change the GENERATESERIES range of Top N to fit your product count. Or make the table with New parameter in Power BI Desktop, which also adds a slicer.
- Add a second ORDERBY column to RANK to break ties, for example `ORDERBY([Sales Amount], DESC, Product[Product], ASC)`.
- For a running share and ABC classes on the same ranking, see T21. For time intelligence, see T10.

## Sources

- [RANKX](https://learn.microsoft.com/en-us/dax/rankx-function-dax)
- [RANK](https://learn.microsoft.com/en-us/dax/rank-function-dax)
- [ORDERBY](https://learn.microsoft.com/en-us/dax/orderby-function-dax)
- [ISINSCOPE](https://learn.microsoft.com/en-us/dax/isinscope-function-dax)
- [TOPN](https://learn.microsoft.com/en-us/dax/topn-function-dax)
- [GENERATESERIES](https://learn.microsoft.com/en-us/dax/generateseries-function)
- [Create and use parameters to visualize variables in Power BI Desktop](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-what-if)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
