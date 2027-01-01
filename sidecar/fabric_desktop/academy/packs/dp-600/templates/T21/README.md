# T21 Pareto (80/20) analysis

Objective 3.1.4 (Write calculations that use DAX variables and functions, such as iterators, table filtering, windowing and information functions). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

A small sales model with eight products and one tie, plus these measures in the Pareto folder:

- **Sales Share**: the product's share of the sales of all selected products.
- **Cumulative Share**: the running share, largest product first. Variables hold the current product's sales and the total. SUMX over FILTER of `ALLSELECTED(Product[Product])` adds every product that sold as much or more.
- **Cumulative Share (WINDOW)**: the same running share with the WINDOW function. The window runs from the first row (`1, ABS`) to the current row (`0, REL`), ordered by sales and then by product name.
- **ABC Class**: A up to 80 percent of cumulative share, B up to 95 percent, C for the rest. Both limits are inclusive.
- **Class A Products**: how many selected products are in class A. It works at the total row and in a card.

## How ties are handled

Energy Bar and Fleece both sold 40.

- **Cumulative Share** uses `>=`, so each tied product adds the other. Both get 98.0 percent and both are class C. Tied products always share a class.
- **Cumulative Share (WINDOW)** needs one row order. Its ORDERBY breaks the tie by product name, so Energy Bar (94.0 percent) comes before Fleece (98.0 percent). Learn says WINDOW adds columns to ORDERBY by itself when rows tie. The explicit name column makes the order plain.
- ABC Class reads Cumulative Share. If you'd rather break ties by name, point ABC Class at the WINDOW measure. Energy Bar would then be class B. Pick one rule and write it down.

## Things to know

- ALLSELECTED makes the analysis follow slicers. With a Month slicer on Jan, the shares are of January sales only.
- The cumulative measures return blank at the total row (ISINSCOPE) and for products with no sales in the selection. A running share has no meaning at the total.
- Class A Products inlines the share logic with ADDCOLUMNS. It doesn't call Cumulative Share inside an iterator, so the ISINSCOPE test there can't blank it.
- Both cumulative measures evaluate Sales Amount once per product per row. That's fine for a few hundred products. Test with your own product count before you rely on it.

## Sample totals to check

Each month sums to 500.00, so total sales are 1,000.00. Table with Product on rows and no filters:

| Product | Sales Amount | Sales Share | Cumulative Share | Cumulative Share (WINDOW) | ABC Class |
| --- | --- | --- | --- | --- | --- |
| Alpine Tent | 400.00 | 40.0% | 40.0% | 40.0% | A |
| Bike Helmet | 250.00 | 25.0% | 65.0% | 65.0% | A |
| Camp Stove | 150.00 | 15.0% | 80.0% | 80.0% | A |
| Day Pack | 100.00 | 10.0% | 90.0% | 90.0% | B |
| Energy Bar | 40.00 | 4.0% | 98.0% | 94.0% | C |
| Fleece | 40.00 | 4.0% | 98.0% | 98.0% | C |
| Glove Liner | 15.00 | 1.5% | 99.5% | 99.5% | C |
| Headlamp | 5.00 | 0.5% | 100.0% | 100.0% | C |
| Total | 1,000.00 | 100.0% | (blank) | (blank) | (blank) |

Class A Products is 3. Camp Stove sits exactly on 80 percent and is class A because the limit is inclusive.

With a Month slicer on Jan (sales 500.00), four products have sales and Bike Helmet ties Day Pack at 100:

| Product | Sales Amount | Cumulative Share | Cumulative Share (WINDOW) | ABC Class |
| --- | --- | --- | --- | --- |
| Alpine Tent | 250.00 | 50.0% | 50.0% | A |
| Bike Helmet | 100.00 | 90.0% | 70.0% | B |
| Day Pack | 100.00 | 90.0% | 90.0% | B |
| Camp Stove | 50.00 | 100.0% | 100.0% | C |

Class A Products is 1. Under WINDOW, Bike Helmet would be class A (70.0 percent), which shows why the tie rule matters.

With a Month slicer on Feb (sales 500.00), Class A Products is 3: Alpine Tent and Bike Helmet (150 each, 60.0%) and Camp Stove (80.0%).

## Files

- `tables/Sales.tmdl` (all Pareto measures)
- `tables/Product.tmdl`, `tables/Date.tmdl`
- `relationships.tmdl`

## Next steps when you adapt it

- Change `Product[Product]` to the column you classify, such as customer or supplier.
- Move the 0.80 and 0.95 limits into a what-if style parameter table, as T20 does for Top N.
- Show a Pareto chart with a line and clustered column chart. Put Sales Amount on the columns and Cumulative Share on the line, sorted by Sales Amount.
- For plain ranks and a Top N with an Others row, see T20.

## Sources

- [WINDOW](https://learn.microsoft.com/en-us/dax/window-function-dax)
- [ORDERBY](https://learn.microsoft.com/en-us/dax/orderby-function-dax)
- [ISINSCOPE](https://learn.microsoft.com/en-us/dax/isinscope-function-dax)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
