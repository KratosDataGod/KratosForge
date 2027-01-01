# T11 Year-to-date and month-to-date

Objective 3.1.4 (Write calculations that use DAX variables and functions, such as iterators, table filtering, windowing and information functions). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

- **Sales YTD** uses TOTALYTD. **Sales YTD (DATESYTD)** gives the same result with CALCULATE and DATESYTD. Both run from January 1 to the last date in context.
- **Sales MTD** uses CALCULATE with DATESMTD. It runs from the first of the month to the last date in context.
- **Sales Fiscal YTD** passes the year_end_date argument `"6-30"` to TOTALYTD, so the year ends on June 30. **Sales Fiscal YTD (DATESYTD)** does the same with DATESYTD. The year part of the string is ignored.
- **Date** covers all of 2025 and 2026 with no gaps. It has a Fiscal Year column (July to June, named for the year it ends in) so you can see fiscal totals.
- **Sales** has 21 orders. January 2025 has seven daily orders so you can watch MTD build up day by day. The last order is on March 20, 2026.

## Why the date table must be marked

- These measures use classic time intelligence functions. Learn says you must mark your date table when you use them.
- When you mark it, Power BI Desktop checks that the date column has unique values, no blanks and contiguous dates. Time intelligence functions return only dates that exist in that column, so a gap gives wrong totals.
- Point the functions at the date table's column (`'Date'[Date]`), never at a date column in the fact table.
- Marking the table also removes the hidden auto date/time table for it.
- Learn recommends the newer calendar-based time intelligence (preview), which doesn't need a marked table. This template sticks to the classic functions.

## Things to know

- The year_end_date string is read in the locale of the client that created the model. The DATESYTD page shows `"6-30"` for a US locale and the TOTALYTD page recommends a month/day form such as `"6/30"`. Test it in your locale.
- At a Year row the last date in context is December 31. So MTD shows December only, and Fiscal YTD on the 2025 row shows July to December 2025.
- The 2026 Year row shows blank for Fiscal YTD and MTD. The last date is December 31, 2026, and nothing sold from July to December 2026.
- FY2025 and FY2027 are partial here because the Date table holds calendar years 2025 and 2026. In your model, cover full fiscal years too.

## Sample totals to check

Matrix with Year and Month on rows:

| Period | Sales Amount | Sales YTD | Sales MTD | Sales Fiscal YTD |
| --- | --- | --- | --- | --- |
| Jan 2025 | 100.00 | 100.00 | 100.00 | 100.00 |
| Feb 2025 | 120.00 | 220.00 | 120.00 | 220.00 |
| Mar 2025 | 90.00 | 310.00 | 90.00 | 310.00 |
| Jun 2025 | 100.00 | 650.00 | 100.00 | 650.00 |
| Jul 2025 | 140.00 | 790.00 | 140.00 | 140.00 |
| Dec 2025 | 210.00 | 1,600.00 | 210.00 | 950.00 |
| 2025 | 1,600.00 | 1,600.00 | 210.00 | 950.00 |
| Jan 2026 | 130.00 | 130.00 | 130.00 | 1,080.00 |
| Feb 2026 | 150.00 | 280.00 | 150.00 | 1,230.00 |
| Mar 2026 | 110.00 | 390.00 | 110.00 | 1,340.00 |
| Jun 2026 | (blank) | 390.00 | (blank) | 1,340.00 |
| Jul 2026 | (blank) | 390.00 | (blank) | (blank) |
| 2026 | 390.00 | 390.00 | (blank) | (blank) |

The two DATESYTD measures match the TOTALYTD measures in every row.

Sales MTD on Date rows in January 2025:

| Date | Sales Amount | Sales MTD |
| --- | --- | --- |
| Jan 8, 2025 | 25.00 | 75.00 |
| Jan 9, 2025 | 12.00 | 87.00 |
| Jan 13, 2025 | 13.00 | 100.00 |
| Jan 31, 2025 | (blank) | 100.00 |

Sales Fiscal YTD with Fiscal Year on rows: FY2025 is 650.00 (January to June 2025), FY2026 is 1,340.00 (July 2025 to March 2026) and FY2027 is blank.

Monthly sales in 2025 are 100, 120, 90, 110, 130, 100, 140, 150, 120, 160, 170 and 210, so 1,600 in all. January to June is 650 and July to December is 950. Sales in 2026 are 130 (Jan), 150 (Feb) and 110 (Mar), so 390.

## Files

- `tables/Sales.tmdl` (the measures)
- `tables/Date.tmdl`
- `relationships.tmdl`

## Next steps when you adapt it

- If your model already has a date table, copy only the measures. Change `'Date'[Date]` to your table and column.
- Mark your date table before you test.
- Change `"6-30"` to your own year end, such as `"3-31"`.
- Add QTD with `CALCULATE([Sales Amount], DATESQTD('Date'[Date]))`.
- To apply MTD, QTD and YTD to many measures at once, see the calculation group in T10.
- Compare YTD with the same span last year in T13.

## Sources

- [TOTALYTD](https://learn.microsoft.com/en-us/dax/totalytd-function-dax)
- [DATESYTD](https://learn.microsoft.com/en-us/dax/datesytd-function-dax)
- [DATESMTD](https://learn.microsoft.com/en-us/dax/datesmtd-function-dax)
- [Set and use date tables in Power BI Desktop](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-date-tables)
- [Implement time-based calculations in Power BI](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-time-intelligence)
- [Specify Mark as Date Table for use with time intelligence](https://learn.microsoft.com/en-us/analysis-services/tabular-models/specify-mark-as-date-table-for-use-with-time-intelligence-ssas-tabular)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
