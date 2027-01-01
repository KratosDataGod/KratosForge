# T48 Dynamic format strings

Objective 3.1.5 (Implement calculation groups, dynamic format strings and field parameters). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

A dynamic format string is a DAX expression that returns the format string for a measure. The measure keeps its numeric data type, so charts still work. FORMAT() would turn the value into text. In TMDL the expression sits under the measure as `formatStringDefinition`.

- **Sales (Compact)**: the same value as Sales Amount, shown as 850, 12.4K, 3.4M or 2.1B. The expression picks a format by the size of SELECTEDMEASURE().
- **Converted Sales**: Sales Amount times the rate of the selected currency. Its format string is `SELECTEDVALUE(Currency[Format], "$#,0.00")`, so the symbol and decimals follow the Currency slicer.
- **Converted Sales (Compact)**: both ideas at once. It builds the string from the selected symbol and a K, M or B suffix.
- **Currency**: a small disconnected table (USD, EUR and JPY) with a rate and a format string per row. Use its Code column in a single-select slicer. With no currency or several selected, the measures fall back to US dollars.
- **Exchange Rate** is a hidden helper measure. **Sales Amount** has a static format string, for comparison.

## How the compact format works

In a custom format string, two adjacent commas, or a comma just left of the decimal point, scale the number down by 1,000 for each comma. So `#,0,.0\K` shows 12,400 as 12.4K and `#,0,,.0\M` shows 3,400,000 as 3.4M. The backslash shows the next character as a literal.

## Sample totals to check

Values by Region. Set each visual's Display units to None first, or Auto display units can override the format.

| Region | Sales (Compact) | Converted Sales, EUR | Converted Sales, JPY | Converted Sales (Compact), EUR | Converted Sales (Compact), JPY |
| --- | --- | --- | --- | --- | --- |
| North | 850 | €765.00 | ¥127,500 | €765 | ¥127.5K |
| South | 12.4K | €11,160.00 | ¥1,860,000 | €11.2K | ¥1.9M |
| East | 3.4M | €3,060,000.00 | ¥510,000,000 | €3.1M | ¥510.0M |
| West | 2.1B | €1,890,000,000.00 | ¥315,000,000,000 | €1.9B | ¥315.0B |
| Total | 2.1B | €1,893,071,925.00 | ¥315,511,987,500 | €1.9B | ¥315.5B |

Sales Amount in US dollars is 850 + 12,400 + 3,400,000 + 2,100,000,000 = 2,103,413,250.00. The EUR rate is 0.9 and the JPY rate is 150. With USD or no currency selected, Converted Sales equals Sales Amount and shows as $2,103,413,250.00.

## Files

- `tables/Sales.tmdl`
- `tables/Currency.tmdl`

## Next steps when you adapt it

- Put your own format strings in the Currency table, or in your currency dimension. Learn's example uses a table of country or region format strings in the same way.
- Swap the fixed rate for a rate table by date. Convert at the grain of the rate before you sum.
- Reference the measure in its own format string by name or with SELECTEDMEASURE().
- If the model also has a calculation group, Power BI treats measures as the variant data type. A measure reused as a format string can then error. Wrap it in `FORMAT([Measure], "")`. Calculation groups are in T10.
- Dynamic format strings apply only to model measures. Report measures in a live connect report can't have them.

## Sources

- [Create dynamic format strings for measures](https://learn.microsoft.com/en-us/power-bi/create-reports/desktop-dynamic-format-strings)
- [FORMAT](https://learn.microsoft.com/en-us/dax/format-function-dax)
- [Create calculation groups](https://learn.microsoft.com/en-us/power-bi/transform-model/calculation-groups)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
