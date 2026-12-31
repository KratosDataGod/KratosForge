# T14 Rolling periods

Objective 3.1.4 (Write calculations that use DAX variables and functions, such as iterators, table filtering, windowing and information functions). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

- **Sales R3M** is a rolling 3-month total. It passes `DATESINPERIOD('Date'[Date], LastDateInContext, -3, MONTH)` to CALCULATE, so the window ends on the last date in context and goes back three months.
- **Sales R12M** is the rolling 12-month total, built the same way.
- **Sales R12M Avg** divides Sales R12M by 12. It's blank until 12 calendar months of sales history exist.
- **Sales 7D Moving Avg** is a moving average over days. It divides the last 7 days of sales by 7, so a day with no sales counts as zero. It's blank until 7 days of history exist.
- Each measure keeps the last date in context in a variable. The two averages also find the first sales date with `CALCULATE(MIN(Sales[OrderDate]), REMOVEFILTERS('Date'))` and count the history with DATEDIFF.
- **Date** covers all of 2025 and 2026 with no gaps. **Sales** has 21 orders from January 2025 to March 20, 2026. January 2025 has seven daily orders for the moving average.

## Things to know

- Mark Date as the date table. DATESINPERIOD is a classic time intelligence function here, and Learn says those need a marked date table with no missing dates.
- DATESINPERIOD returns only dates that exist in the Date column. In January 2025 the 3-month window reaches back to November 2024, but the Date table starts on January 1, 2025. So Sales R3M shows a part window (100.00) and doesn't warn you. That's why the averages check the history first.
- The history check counts from the first sale, not from the first row of the Date table. DATEDIFF counts interval boundaries, so +1 makes the first month or day count as one.
- At a Year row the last date is December 31. So the 2026 row shows Sales R3M blank and Sales R12M Avg as 390 / 12 = 32.50.
- The 7-day average is meant for Date rows. At a Month row it shows the 7 days that end the month.
- A window with no sales at all returns blank, not zero, because DIVIDE of a blank total is blank.

## Sample totals to check

Matrix with Year and Month on rows:

| Period | Sales Amount | Sales R3M | Sales R12M | Sales R12M Avg |
| --- | --- | --- | --- | --- |
| Jan 2025 | 100.00 | 100.00 | 100.00 | (blank) |
| Feb 2025 | 120.00 | 220.00 | 220.00 | (blank) |
| Mar 2025 | 90.00 | 310.00 | 310.00 | (blank) |
| Apr 2025 | 110.00 | 320.00 | 420.00 | (blank) |
| Nov 2025 | 170.00 | 450.00 | 1,390.00 | (blank) |
| Dec 2025 | 210.00 | 540.00 | 1,600.00 | 133.33 |
| Jan 2026 | 130.00 | 510.00 | 1,630.00 | 135.83 |
| Feb 2026 | 150.00 | 490.00 | 1,660.00 | 138.33 |
| Mar 2026 | 110.00 | 390.00 | 1,680.00 | 140.00 |
| Apr 2026 | (blank) | 260.00 | 1,570.00 | 130.83 |
| 2025 | 1,600.00 | 540.00 | 1,600.00 | 133.33 |
| 2026 | 390.00 | (blank) | 390.00 | 32.50 |

Sales 7D Moving Avg on Date rows in January 2025:

| Date | Sales Amount | Last 7 days | Sales 7D Moving Avg |
| --- | --- | --- | --- |
| Jan 2 to Jan 7 | 10, 15, 20, 5 on Jan 2, 3, 6 and 7 | (not enough history) | (blank) |
| Jan 8 | 25.00 | 75 (Jan 2 to 8) | 10.71 |
| Jan 9 | 12.00 | 77 (Jan 3 to 9) | 11.00 |
| Jan 10 | (blank) | 62 (Jan 4 to 10) | 8.86 |
| Jan 13 | 13.00 | 55 (Jan 7 to 13) | 7.86 |
| Jan 14 | (blank) | 50 (Jan 8 to 14) | 7.14 |
| Jan 15 | (blank) | 25 (Jan 9 to 15) | 3.57 |
| Jan 16 to Jan 19 | (blank) | 13 (only Jan 13) | 1.86 |
| Jan 20 | (blank) | none | (blank) |

The first sale is on January 2, 2025, so January 8 is the first day with 7 days of history. December 2025 is the first month with 12 months of history.

Monthly sales in 2025 are 100, 120, 90, 110, 130, 100, 140, 150, 120, 160, 170 and 210, so 1,600 in all. Sales in 2026 are 130 (Jan), 150 (Feb) and 110 (Mar), so 390. January 2025 is made of 10 (Jan 2), 15 (Jan 3), 20 (Jan 6), 5 (Jan 7), 25 (Jan 8), 12 (Jan 9) and 13 (Jan 13). Each 12-month window drops its oldest month and adds the newest. For example, Mar 2026 is 1,600 - 100 - 120 - 90 + 130 + 150 + 110 = 1,680.

## Files

- `tables/Sales.tmdl` (the measures)
- `tables/Date.tmdl`
- `relationships.tmdl`

## Next steps when you adapt it

- If your model already has a date table, copy only the measures. Change `'Date'[Date]` and `Sales[OrderDate]` to your columns.
- Mark your date table before you test.
- Change the window by changing the number and interval, such as `-6, MONTH` or `-30, DAY`. Change the divisor and the history check to match.
- To divide by the days that had sales, not by 7, use AVERAGEX over the dates in the window. Then a quiet day doesn't pull the average down.
- For year-to-date totals see T11. For prior-period comparisons see T12.

## Sources

- [DATESINPERIOD](https://learn.microsoft.com/en-us/dax/datesinperiod-function-dax)
- [DATEDIFF](https://learn.microsoft.com/en-us/dax/datediff-function-dax)
- [DIVIDE function and the divide operator](https://learn.microsoft.com/en-us/dax/best-practices/dax-divide-function-operator)
- [Use variables to improve your DAX formulas](https://learn.microsoft.com/en-us/dax/best-practices/dax-variables)
- [Set and use date tables in Power BI Desktop](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-date-tables)
- [Implement time-based calculations in Power BI](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-time-intelligence)
