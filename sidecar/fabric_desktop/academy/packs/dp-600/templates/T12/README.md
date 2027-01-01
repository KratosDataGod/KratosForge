# T12 Prior-period comparisons

Objective 3.1.4 (Write calculations that use DAX variables and functions, such as iterators, table filtering, windowing and information functions). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

- **Sales PM** uses PREVIOUSMONTH and **Sales PQ** uses PREVIOUSQUARTER. Each returns the whole month or quarter before the first date in context.
- **Sales MoM Change** uses VAR and RETURN to subtract Sales PM from Sales Amount. It's blank unless both values exist.
- **Sales SPLY** uses SAMEPERIODLASTYEAR. **Sales PY (DATEADD)** shifts the dates back one year with DATEADD. Learn says the two return the same dates.
- **Sales PY (PARALLELPERIOD)** and **Sales PQ (PARALLELPERIOD)** shift back one year or one quarter and then fill out whole periods. **Sales PQ (DATEADD)** shifts back three months and keeps the same span.
- **Date** covers all of 2025 and 2026 with no gaps. **Sales** has 21 orders from January 2025 to March 20, 2026.

## DATEADD and PARALLELPERIOD in totals

- DATEADD shifts the dates in context and keeps their span. A month moves to one earlier month.
- PARALLELPERIOD shifts the first and last dates and then fills out every partial period at the interval you name. A month shifted back one quarter becomes the whole earlier quarter.
- So at Month rows Sales PQ (DATEADD) shows one month and Sales PQ (PARALLELPERIOD) shows a full quarter. The DATEADD months add up to the quarter total. The PARALLELPERIOD months don't, because each one already holds the whole quarter.
- With YEAR as the interval, PARALLELPERIOD shows all of last year on every month row.
- At the Quarter and Year rows the selection is already whole periods, so the two functions agree.

## Things to know

- Mark Date as the date table. These are classic time intelligence functions, and Learn says they need a marked date table with no missing dates.
- PREVIOUSMONTH and PREVIOUSQUARTER look at the first date in context. At the Q1 2026 and 2026 rows that is January 1, 2026. So Sales PM shows December 2025 and Sales MoM Change compares a quarter or a year with one month. Show MoM measures at Month rows only.
- DATEADD returns an error if the dates in context don't form a contiguous range, for example when a slicer picks January and March only.
- At the 2026 row, the quarter shift covers October 2025 to September 2026. That holds 540 from Q4 2025 and 390 from 2026, so 930.

## Sample totals to check

Matrix with Year, Quarter and Month on rows, filtered to 2026:

| Period | Sales Amount | Sales PM | Sales MoM Change | Sales PQ | Sales SPLY | Sales PY (DATEADD) | Sales PY (PARALLELPERIOD) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Jan 2026 | 130.00 | 210.00 | -80.00 | 540.00 | 100.00 | 100.00 | 1,600.00 |
| Feb 2026 | 150.00 | 130.00 | 20.00 | 540.00 | 120.00 | 120.00 | 1,600.00 |
| Mar 2026 | 110.00 | 150.00 | -40.00 | 540.00 | 90.00 | 90.00 | 1,600.00 |
| Q1 2026 | 390.00 | 210.00 | 180.00 | 540.00 | 310.00 | 310.00 | 1,600.00 |
| 2026 | 390.00 | 210.00 | 180.00 | 540.00 | 1,600.00 | 1,600.00 | 1,600.00 |

The quarter shift, same rows:

| Period | Sales PQ (DATEADD) | Sales PQ (PARALLELPERIOD) |
| --- | --- | --- |
| Jan 2026 | 160.00 | 540.00 |
| Feb 2026 | 170.00 | 540.00 |
| Mar 2026 | 210.00 | 540.00 |
| Q1 2026 | 540.00 | 540.00 |
| 2026 | 930.00 | 930.00 |

Monthly sales in 2025 are 100, 120, 90, 110, 130, 100, 140, 150, 120, 160, 170 and 210, so 1,600 in all. Q1 2025 is 310 and Q4 2025 is 540 (160, 170 and 210). Sales in 2026 are 130 (Jan), 150 (Feb) and 110 (Mar), so 390.

## Files

- `tables/Sales.tmdl` (the measures)
- `tables/Date.tmdl`
- `relationships.tmdl`

## Next steps when you adapt it

- If your model already has a date table, copy only the measures. Change `'Date'[Date]` to your table and column.
- Mark your date table before you test.
- Use SAMEPERIODLASTYEAR or DATEADD when a period should match the same span last year. Use PARALLELPERIOD when every row should show a whole earlier period.
- Turn a prior-period value into growth with the pattern in T13.
- To apply PY to many measures at once, see the calculation group in T10.

## Sources

- [PREVIOUSMONTH](https://learn.microsoft.com/en-us/dax/previousmonth-function-dax)
- [PREVIOUSQUARTER](https://learn.microsoft.com/en-us/dax/previousquarter-function-dax)
- [SAMEPERIODLASTYEAR](https://learn.microsoft.com/en-us/dax/sameperiodlastyear-function-dax)
- [DATEADD](https://learn.microsoft.com/en-us/dax/dateadd-function-dax)
- [PARALLELPERIOD](https://learn.microsoft.com/en-us/dax/parallelperiod-function-dax)
- [Use variables to improve your DAX formulas](https://learn.microsoft.com/en-us/dax/best-practices/dax-variables)
- [Set and use date tables in Power BI Desktop](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-date-tables)
- [Implement time-based calculations in Power BI](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-time-intelligence)
