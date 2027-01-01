# T22 Financial statement lines

Objectives 3.1.4 (Write calculations that use DAX variables and functions, such as iterators, table filtering, windowing and information functions) and 3.1.5 (Implement calculation groups, dynamic format strings and field parameters). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

A profit and loss statement driven by a layout table. One measure works out every line, and a dynamic format string shows amount lines as numbers and ratio lines as percentages. For a star schema finance model with an account hierarchy and budget, see T02.

- **Statement Line** (layout table, no relationships): ten lines with Line, Order, Type, Sign, Account From, Account To and Format String. Line sorts by Order.
  - **Detail** lines sum the GL accounts in their range and apply their sign. Revenue is +1. Cost of sales, Operating expenses, Interest expense and Income tax are -1.
  - **Subtotal** lines (Gross profit, Operating income and Net income) add every detail line above them.
  - **Percent** lines (Gross margin % and Net margin %) divide the running total above them by Revenue.
- **GL** (fact): one row per posting with an account number and a positive natural balance. January and February 2026.
- **Date**: every day of 2026.
- Measures in the Statement display folder:
  - **Detail Amount** (hidden) iterates the detail lines in context with SUMX. For each line it sums GL amounts between Account From and Account To with CALCULATE, then multiplies by Sign. Variables hold the range and sign of the current line.
  - **Statement Amount** reads the line's type and order into variables. It works out the running total of detail lines above the line and the Revenue line. Then SWITCH on the type returns the detail amount, the running total or the ratio.
  - Its format string is `SELECTEDVALUE('Statement Line'[Format String], "#,0.00")`. So Gross margin % shows 50.0% while the lines around it show 6,000.00.

## Things to know

- The statement's total row is blank on purpose. A sum of every line, ratios included, means nothing.
- The subtotal rule is "every detail line above me". To add a line, give it an Order in the right place. No DAX changes.
- The account range filters GL[AccountNumber] inside CALCULATE. That overrides any slicer on the same column. Wrap the filters in KEEPFILTERS if you want a slicer on accounts to still apply.
- Once a measure has a dynamic format string, it keeps its numeric type, so the statement still works in charts. FORMAT() would turn it into text.

## Sample totals to check

Matrix with Line on rows, Month on columns and Statement Amount as the value:

| Line | Jan | Feb | Total |
| --- | --- | --- | --- |
| Revenue | 12,000.00 | 15,000.00 | 27,000.00 |
| Cost of sales | -6,000.00 | -7,000.00 | -13,000.00 |
| Gross profit | 6,000.00 | 8,000.00 | 14,000.00 |
| Gross margin % | 50.0% | 53.3% | 51.9% |
| Operating expenses | -3,500.00 | -3,500.00 | -7,000.00 |
| Operating income | 2,500.00 | 4,500.00 | 7,000.00 |
| Interest expense | -200.00 | -200.00 | -400.00 |
| Income tax | -500.00 | -900.00 | -1,400.00 |
| Net income | 1,800.00 | 3,400.00 | 5,200.00 |
| Net margin % | 15.0% | 22.7% | 19.3% |

How the numbers come out:

- Revenue is accounts 4010 and 4020. January is 10,000 + 2,000 = 12,000. February is 12,000 + 3,000 = 15,000.
- Operating expenses are accounts 6010 and 6020, so 2,500 + 1,000 = 3,500 each month.
- Gross profit is 12,000 - 6,000 = 6,000 in January. Gross margin % is 6,000 / 12,000 = 50.0%. In February it's 8,000 / 15,000 = 53.3%.
- Net income for the two months is 27,000 - 13,000 - 7,000 - 400 - 1,400 = 5,200. Net margin % is 5,200 / 27,000 = 19.3%.

## Files

- `tables/Statement Line.tmdl`, `tables/GL.tmdl`
- `tables/Date.tmdl`
- `relationships.tmdl`

## Next steps when you adapt it

- Change the account ranges to match your chart of accounts. Keep each detail line's range from overlapping the others, or an account counts twice.
- If your GL stores credits as negatives, set the signs so each line reads the way finance expects. Check Net income against a trial balance.
- If you have an Account dimension, filter its account number column in Detail Amount and relate it to GL.
- Add a budget column by copying Statement Amount and pointing Detail Amount at a budget table. T02 has a budget fact you can use.
- For more format string patterns, see T48.

## Sources

- [SWITCH](https://learn.microsoft.com/en-us/dax/switch-function-dax)
- [SUMX](https://learn.microsoft.com/en-us/dax/sumx-function-dax)
- [CALCULATE](https://learn.microsoft.com/en-us/dax/calculate-function-dax)
- [Use variables to improve your DAX formulas](https://learn.microsoft.com/en-us/dax/best-practices/dax-variables)
- [DIVIDE function or divide operator](https://learn.microsoft.com/en-us/dax/best-practices/dax-divide-function-operator)
- [Create dynamic format strings for measures](https://learn.microsoft.com/en-us/power-bi/create-reports/desktop-dynamic-format-strings)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
