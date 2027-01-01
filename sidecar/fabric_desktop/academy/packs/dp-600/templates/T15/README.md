# T15 Budget versus actual

Objective 3.1.4 (Write calculations that use DAX variables and functions, such as iterators, table filtering, windowing and information functions). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

The measure patterns for comparing actuals with a budget partway through a year. For a full finance model with accounts, cost centers and signs, see T02. This template keeps the model tiny so every number is easy to check.

- **Actuals** (fact): one row per posting. The last posting is April 10, 2026.
- **Budget** (fact): one row per month. MonthStart relates to Date[Date] with a normal one-to-many relationship.
- **Date**: every day of 2026. It has two hidden helper columns, Month Start and Days In Month.
- Measures in the Budget and actual display folder:
  - **Actual** and **Budget Amount** are plain sums. Budget Amount includes months that haven't happened yet.
  - **Last Actual Date** (hidden) is the latest Actuals date with the Date filter removed.
  - **Budget To Date** iterates the Date rows up to the last actual date with SUMX. For each day it finds that month's budget and divides it by the days in the month. So April counts 10 of its 30 days.
  - **Variance** is Actual minus Budget To Date. It's blank after the last actual date, so future months don't show a false shortfall.
  - **Variance %** divides Variance by Budget To Date with DIVIDE.
  - **Remaining Budget** is Budget Amount minus Budget To Date.
  - **Forecast** is Actual plus Remaining Budget. At the year level it's the full-year forecast.
  - **Full Year Forecast** removes the Date filter and keeps the year, so every month shows the same full-year number.
- Variables (VAR and RETURN) hold the last actual date and the budget to date, so each is evaluated once per measure.

## Things to know

- Comparing Actual with the full Budget Amount mid-year is misleading. April would show 1,300 against 3,600, a shortfall of 2,300, though April is only one third over. Budget To Date fixes that.
- The daily spread here is even. If your business is seasonal within a month, store budget at day grain or add day weights.
- Budget Amount shows the whole month on day 1 when a visual shows single days. T02 shows a guard for that.
- Last Actual Date ignores Date filters but keeps any other filter. With a region slicer, each region would stop at its own last posting. Use REMOVEFILTERS on that table too if you want one cutoff for all.

## Sample totals to check

Matrix with Month (and Quarter) on rows:

| Period | Actual | Budget Amount | Budget To Date | Variance | Variance % | Remaining Budget | Forecast | Full Year Forecast |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Jan | 3,300.00 | 3,100.00 | 3,100.00 | 200.00 | 6.5% | 0.00 | 3,300.00 | 48,020.00 |
| Feb | 2,600.00 | 2,800.00 | 2,800.00 | -200.00 | -7.1% | 0.00 | 2,600.00 | 48,020.00 |
| Mar | 3,500.00 | 3,100.00 | 3,100.00 | 400.00 | 12.9% | 0.00 | 3,500.00 | 48,020.00 |
| Apr | 1,300.00 | 3,600.00 | 1,200.00 | 100.00 | 8.3% | 2,400.00 | 3,700.00 | 48,020.00 |
| May | (blank) | 3,720.00 | (blank) | (blank) | (blank) | 3,720.00 | 3,720.00 | 48,020.00 |
| Q1 | 9,400.00 | 9,000.00 | 9,000.00 | 400.00 | 4.4% | 0.00 | 9,400.00 | 48,020.00 |
| Q2 | 1,300.00 | 10,920.00 | 1,200.00 | 100.00 | 8.3% | 9,720.00 | 11,020.00 | 48,020.00 |
| 2026 | 10,700.00 | 47,520.00 | 10,200.00 | 500.00 | 4.9% | 37,320.00 | 48,020.00 | 48,020.00 |

How the numbers come out:

- The budget is 100 a day in Q1, 120 a day in Q2 and 150 a day in July to December. So the full year is 90 × 100 + 91 × 120 + 184 × 150 = 9,000 + 10,920 + 27,600 = 47,520.
- Actual is 2,000 + 1,300 (Jan), 2,600 (Feb), 3,500 (Mar) and 1,300 (Apr 10), so 10,700.
- Budget To Date is 9,000 for Q1 plus 10 April days × 120 = 1,200, so 10,200.
- Variance is 10,700 - 10,200 = 500, and 500 / 10,200 = 4.9%.
- Forecast is 10,700 + (47,520 - 10,200) = 48,020.

## Files

- `tables/Actuals.tmdl`, `tables/Budget.tmdl`
- `tables/Date.tmdl`
- `relationships.tmdl`

## Next steps when you adapt it

- Point the measures at your own actual and budget tables. Keep Budget To Date's SUMX over Date so part months stay fair.
- Mark Date as the date table in Power BI Desktop. Extend it to cover every year your facts hold.
- For signs, accounts and cost centers, use the model in T02 and add these measures to it.
- Add time intelligence to every measure at once with the calculation group in T10.

## Sources

- [Use variables to improve your DAX formulas](https://learn.microsoft.com/en-us/dax/best-practices/dax-variables)
- [SUMX](https://learn.microsoft.com/en-us/dax/sumx-function-dax)
- [CALCULATE](https://learn.microsoft.com/en-us/dax/calculate-function-dax)
- [DIVIDE function or divide operator](https://learn.microsoft.com/en-us/dax/best-practices/dax-divide-function-operator)
- [Many-to-many relationship guidance (relate higher grain facts)](https://learn.microsoft.com/en-us/power-bi/guidance/relationships-many-to-many)
- [Set and use date tables in Power BI Desktop](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-date-tables)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
