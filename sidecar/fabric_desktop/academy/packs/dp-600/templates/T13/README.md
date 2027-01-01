# T13 Year-over-year growth

Objective 3.1.4 (Write calculations that use DAX variables and functions, such as iterators, table filtering, windowing and information functions). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

- **Sales PY** uses SAMEPERIODLASTYEAR to get the same dates one year back.
- **Sales YoY** stores the current and prior values in variables and returns the difference. It's blank when either year has no sales.
- **Sales YoY %** divides the difference by the prior year with DIVIDE. DIVIDE returns blank when the prior year is blank or zero, so a year with no history shows blank, not an error or an infinite growth rate. It's also blank when the current period has no sales.
- **Sales YTD Comparable** and **Sales PY YTD Comparable** cut year to date off at the last date that has sales. They then compare that span with the same span last year.
- **Sales YoY YTD** and **Sales YoY YTD %** are growth on those matching spans.
- **Date** covers all of 2025 and 2026 with no gaps. **Sales** has 21 orders from January 2025 to March 20, 2026.

## The partial-year trap

- On March 20, 2026 the year 2026 holds less than three months of sales. Sales YoY % on the 2026 row compares those months with all twelve months of 2025, so it shows a fall of 75.63%.
- Year to date alone doesn't fix it. At the 2026 row DATESYTD runs to December 31, 2026, and the prior year still covers all of 2025.
- The Comparable measures find the last sales date with `CALCULATE(MAX(Sales[OrderDate]), REMOVEFILTERS('Date'))`. They keep only the year-to-date dates up to it and pass those dates to SAMEPERIODLASTYEAR. So 2026 (January 1 to March 20) is compared with January 1 to March 20, 2025, a growth of 25.81%.
- Periods that start after the last sales date, such as April 2026, show blank.

## Things to know

- Mark Date as the date table. These are classic time intelligence functions, and Learn says they need a marked date table with no missing dates.
- Variables are evaluated once, so the prior-year value isn't computed twice. Learn shows the same growth pattern in its article on variables.
- 2025 shows blank growth because the Date table has no 2024 dates. That is the blank-prior-year case.
- The last sales date ignores filters on Date only. A slicer on another table, such as a product, changes it.

## Sample totals to check

Matrix with Year and Month on rows:

| Period | Sales Amount | Sales PY | Sales YoY | Sales YoY % |
| --- | --- | --- | --- | --- |
| Jan 2025 | 100.00 | (blank) | (blank) | (blank) |
| 2025 | 1,600.00 | (blank) | (blank) | (blank) |
| Jan 2026 | 130.00 | 100.00 | 30.00 | 30.00% |
| Feb 2026 | 150.00 | 120.00 | 30.00 | 25.00% |
| Mar 2026 | 110.00 | 90.00 | 20.00 | 22.22% |
| Apr 2026 | (blank) | 110.00 | (blank) | (blank) |
| 2026 | 390.00 | 1,600.00 | -1,210.00 | -75.63% |

The same rows with the Comparable measures:

| Period | Sales YTD Comparable | Sales PY YTD Comparable | Sales YoY YTD | Sales YoY YTD % |
| --- | --- | --- | --- | --- |
| Jan 2025 | 100.00 | (blank) | (blank) | (blank) |
| 2025 | 1,600.00 | (blank) | (blank) | (blank) |
| Jan 2026 | 130.00 | 100.00 | 30.00 | 30.00% |
| Feb 2026 | 280.00 | 220.00 | 60.00 | 27.27% |
| Mar 2026 | 390.00 | 310.00 | 80.00 | 25.81% |
| Apr 2026 | (blank) | (blank) | (blank) | (blank) |
| 2026 | 390.00 | 310.00 | 80.00 | 25.81% |

The 2026 Sales YoY % is -1,210 / 1,600 = -75.625% before rounding. The YTD growth is 80 / 310 = 25.806%. Feb 2026 YTD growth is 60 / 220 = 27.273%.

Monthly sales in 2025 are 100, 120, 90, 110, 130, 100, 140, 150, 120, 160, 170 and 210, so 1,600 in all. Sales in 2026 are 130 (Jan), 150 (Feb) and 110 (Mar), so 390. The March 2025 order is on March 12, so it falls inside the January 1 to March 20 span.

## Files

- `tables/Sales.tmdl` (the measures)
- `tables/Date.tmdl`
- `relationships.tmdl`

## Next steps when you adapt it

- If your model already has a date table, copy only the measures. Change `'Date'[Date]` and `Sales[OrderDate]` to your columns.
- Mark your date table before you test.
- If your data loads up to yesterday, you can use `TODAY() - 1` as the cut-off date. Keep the variable so the rest of the measure stays the same.
- For prior-period functions other than SAMEPERIODLASTYEAR, see T12.
- To apply YoY and YoY % to many measures at once, see the calculation group in T10. For a dynamic format string on YoY %, see T48.

## Sources

- [SAMEPERIODLASTYEAR](https://learn.microsoft.com/en-us/dax/sameperiodlastyear-function-dax)
- [DATESYTD](https://learn.microsoft.com/en-us/dax/datesytd-function-dax)
- [DIVIDE function and the divide operator](https://learn.microsoft.com/en-us/dax/best-practices/dax-divide-function-operator)
- [Use variables to improve your DAX formulas](https://learn.microsoft.com/en-us/dax/best-practices/dax-variables)
- [Set and use date tables in Power BI Desktop](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-date-tables)
- [Implement time-based calculations in Power BI](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-time-intelligence)
