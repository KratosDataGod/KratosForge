# T17 Dynamic currency conversion

Objectives 3.1.4 (Write calculations that use DAX variables and functions, such as iterators, table filtering, windowing and information functions) and 3.1.5 (Implement calculation groups, dynamic format strings and field parameters). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

Sales stored in US dollars, converted at a daily rate into the currency picked in a slicer, with the currency symbol set by a dynamic format string.

- **Sales** (fact): four orders in Q1 2026, in US dollars.
- **Exchange Rate**: one row per day per currency for all of 2026. Rate is units of that currency per 1 US dollar. It relates to Date and to Currency.
- **Currency**: USD, EUR and JPY, with a format string per row. Put Currency[Code] in a single-select slicer.
- **Date**: every day of 2026.
- Measures in the Currency conversion display folder:
  - **Sales USD** is the plain sum, always in dollars.
  - **Daily Rate** (hidden) returns the one rate for the day and currency in context with SELECTEDVALUE.
  - **Converted Sales** iterates the days in context with SUMX. For each day it multiplies that day's sales by that day's rate, then sums. Learn's own currency example uses the same SUMX over Date.
  - **Converted Sales (Average Rate)** is the shortcut to avoid. It multiplies total sales by the average rate over all days in context.
  - **Conversion Gap** is Converted Sales minus the shortcut.
- The three converted measures share one dynamic format string, `SELECTEDVALUE(Currency[Format], "$#,0.00")`. So EUR shows as €3,720.00 and JPY as ¥615,000. With no currency or several selected, the measures fall back to US dollars.
- A variable holds the HASONEVALUE test, so the measure reads as "one currency or not".

## Why the average rate is wrong

The average rate counts every day the same, whether it had sales or not. In January, 1,000 sold on the 5th at 0.90 and 3,000 on the 20th at 0.94. Day by day that's 900 + 2,820 = 3,720 EUR. The average January rate is (15 × 0.90 + 16 × 0.94) / 31 = 28.54 / 31, about 0.9206. And 4,000 × 28.54 / 31 = 3,682.58. At the year level it's worse. The average then includes nine months with no sales at all.

## Sample totals to check

Amounts below are the numbers the measures return. The symbol comes from the format string. EUR rounds to 2 decimals and JPY to whole yen.

Currency slicer set to EUR:

| Period | Sales USD | Converted Sales | Average Rate version | Conversion Gap |
| --- | --- | --- | --- | --- |
| Jan | 4,000.00 | 3,720.00 | 3,682.58 | 37.42 |
| Feb | 2,000.00 | 1,840.00 | 1,877.14 | -37.14 |
| Mar | 500.00 | 450.00 | 445.16 | 4.84 |
| Q1 | 6,500.00 | 6,010.00 | 5,952.56 | 57.44 |
| 2026 | 6,500.00 | 6,010.00 | 5,875.29 | 134.71 |

Currency slicer set to JPY:

| Period | Sales USD | Converted Sales | Average Rate version | Conversion Gap |
| --- | --- | --- | --- | --- |
| Jan | 4,000.00 | 615,000 | 610,323 | 4,677 |
| Feb | 2,000.00 | 296,000 | 299,714 | -3,714 |
| Mar | 500.00 | 75,000 | 73,790 | 1,210 |
| Q1 | 6,500.00 | 986,000 | 975,072 | 10,928 |
| 2026 | 6,500.00 | 986,000 | 975,018 | 10,982 |

With USD or nothing selected, all three converted measures equal Sales USD and the gap is 0.

How the numbers come out:

- EUR rates are 0.90 then 0.94 in January, 0.92 then 0.96 in February and 0.88 then 0.90 in March. The second rate starts on the 16th. From April the rate stays 0.90.
- JPY rates follow the same pattern with 150 and 155, 148 and 152, 145 and 150.
- Sales are 1,000 on Jan 5, 3,000 on Jan 20, 2,000 on Feb 10 and 500 on Mar 25.
- EUR day by day is 900 + 2,820 + 1,840 + 450 = 6,010. JPY is 150,000 + 465,000 + 296,000 + 75,000 = 986,000.
- The 2026 average EUR rate is (15 × 0.90 + 16 × 0.94 + 15 × 0.92 + 13 × 0.96 + 15 × 0.88 + 291 × 0.90) / 365 = 0.90389. Then 6,500 × 0.90389 = 5,875.29.

## Files

- `tables/Sales.tmdl`, `tables/Exchange Rate.tmdl`, `tables/Currency.tmdl`
- `tables/Date.tmdl`
- `relationships.tmdl`

## Next steps when you adapt it

- Load your real daily rates into Exchange Rate. Make sure every day with sales has a rate for every currency. A missing rate makes Daily Rate blank, and that day drops out of the sum without warning.
- If your rate source skips weekends, fill the gaps with the last known rate before you load.
- If your sales are in several currencies, convert to one base currency first, then out to the reporting currency.
- Set visuals' Display units to None so they don't override the format string.
- For more on dynamic format strings, such as compact K, M and B formats, see T48.

## Sources

- [Create dynamic format strings for measures](https://learn.microsoft.com/en-us/power-bi/create-reports/desktop-dynamic-format-strings)
- [SUMX](https://learn.microsoft.com/en-us/dax/sumx-function-dax)
- [LOOKUPVALUE (exchange rate example)](https://learn.microsoft.com/en-us/dax/lookupvalue-function-dax)
- [Use variables to improve your DAX formulas](https://learn.microsoft.com/en-us/dax/best-practices/dax-variables)
- [AVERAGE](https://learn.microsoft.com/en-us/dax/average-function-dax)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
