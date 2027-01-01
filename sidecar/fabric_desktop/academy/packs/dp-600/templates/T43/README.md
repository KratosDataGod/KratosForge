# T43 Analytics testing framework (measure tests)

Objective 3.1.4 (Write calculations that use DAX variables and functions). Native local: DAX queries and a test plan you run in Power BI Desktop. The queries run in Power BI Desktop. Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

Five DAX queries that test the measures of the T01 enterprise sales model, plus a test plan to fill in:

- Each query has an optional DEFINE block and an EVALUATE statement.
- Each query returns one row per test with the columns Test, Expected, Actual and Pass.
- ROW builds one test row. UNION stacks the rows into one result.
- Decimal results pass when they're within a tolerance of 0.0001 of the expected value, held in the variable Tol.
- A blank Actual fails a numeric test, because the difference from the expected value is large.
- `template.md` is a test plan table for your own measures and scenarios.

## How to run a test

1. Open the T01 model in Power BI Desktop and refresh it, so the sample rows load.
2. Select the DAX query view icon on the left side.
3. Paste one file from `tests/` into a query tab and select Run.
4. Check the Pass column in the Results grid. Every row should be True.
5. Copy the grid into the test plan in `template.md` if you want a record.

If you save the model as a Power BI project (PBIP), each query tab is saved as a .dax file in the DAXQueries folder of the semantic model folder. That's a good home for these tests.

## The tests

| File | What it checks |
| --- | --- |
| `01-model-totals.dax` | The five measures with no filters match the T01 totals. |
| `02-blank-when-no-sales.dax` | Margin % and Sales Amount return blank (not zero, not an error) when there are no sales. |
| `03-filter-context.dax` | One product with TREATAS, Sales rows with CALCULATETABLE and filters on category, store, product and month. |
| `04-total-equals-sum-of-parts.dax` | SUMX over VALUES adds up the parts. Additive measures match the total. Order Count doesn't across products. |
| `05-candidate-measure.dax` | A new measure in DEFINE MEASURE, tested before you add it to the model. |

## Sample totals to check

These come from the four rows in the T01 Sales partition.

| Scenario | Sales Amount | Total Cost | Margin | Margin % | Order Count |
| --- | --- | --- | --- | --- | --- |
| No filter | 680.00 | 425.00 | 255.00 | 37.5% | 3 |
| Trail Shoe | 240.00 | 150.00 | 90.00 | 37.5% | 1 |
| Rain Jacket | 180.00 | 110.00 | 70.00 | 38.9% | 1 |
| Desk Lamp | 200.00 | 120.00 | 80.00 | 40.0% | 1 |
| Unknown product | 60.00 | 45.00 | 15.00 | 25.0% | 1 |
| Category Outdoor | 420.00 | 260.00 | 160.00 | 38.1% | 1 |
| Store Pier Street | 420.00 | 260.00 | 160.00 | 38.1% | 1 |
| Store Market Square | 260.00 | 165.00 | 95.00 | 36.5% | 2 |
| January 2025 | 420.00 | 260.00 | 160.00 | 38.1% | 1 |
| March 2025 or 2026 | blank | blank | blank | blank | blank |

The product rows add up to 4 orders, but the total is 3. SO-1001 has two lines with two products, so a distinct count isn't additive. Test 04 expects 4 there on purpose.

The candidate measure Average Order Value in test 05 is 680 / 3 = 226.6667 in total, 420 for Pier Street and 130 for Market Square.

## Files

- `tests/01-model-totals.dax`, `tests/02-blank-when-no-sales.dax`, `tests/03-filter-context.dax`, `tests/04-total-equals-sum-of-parts.dax`, `tests/05-candidate-measure.dax`
- `template.md` (test plan)

## Next steps when you adapt it

- Change the expected values when you swap T01's sample rows for your own data. Compute them by hand or from the source, never from the measure under test.
- Add a test row each time you fix a measure bug, so the bug can't come back unseen.
- Run the tests again after each model change, before you publish.
- When a candidate measure passes, use Update model with changes in DAX query view to add it to the model.

## Sources

- [Work with DAX query view](https://learn.microsoft.com/en-us/power-bi/transform-model/dax-query-view)
- [DAX queries](https://learn.microsoft.com/en-us/dax/dax-queries)
- [MEASURE statement](https://learn.microsoft.com/en-us/dax/measure-statement-dax)
- [VAR](https://learn.microsoft.com/en-us/dax/var-dax)
- [ROW](https://learn.microsoft.com/en-us/dax/row-function-dax)
- [UNION](https://learn.microsoft.com/en-us/dax/union-function-dax)
- [TREATAS](https://learn.microsoft.com/en-us/dax/treatas-function)
- [DIVIDE](https://learn.microsoft.com/en-us/dax/divide-function-dax)
