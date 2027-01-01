# T18 Customer retention

Objective 3.1.4 (Write calculations that use DAX variables and functions, such as iterators, table filtering, windowing and information functions). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

A mini model for month-over-month customer retention:

- **Sales** (fact): one row per order with OrderDate and CustomerKey. Thirteen orders from five customers across January to April 2026.
- **Customer** (dimension): five customers, related one-to-many to Sales.
- **Date** (dimension): every day of 2025 and 2026. Year Month (such as "Jan 2026") is unique across years and sorts by a hidden Year Month Number.

The measures, in the Retention display folder:

- **Active Customers** counts the rows of `VALUES(Sales[CustomerKey])`. That's the distinct customers with an order in the period. It works at any grain.
- **Prior Month Customers** counts the same set one month back.
- **Retained Customers** is `INTERSECT(CurrentCustomers, PriorCustomers)`. Active this month and last month.
- **New Customers** is `EXCEPT(CurrentCustomers, PriorCustomers)`. Active this month but not last month.
- **Lost Customers** is `EXCEPT(PriorCustomers, CurrentCustomers)`. Active last month but not this month.
- **Retention Rate** is `DIVIDE(RetainedCount, PriorCount)`. DIVIDE returns blank, not an error, when last month had no customers.
- **Order Count** sits beside Active Customers so you can see that two orders from one customer count as one active customer.

Every retention measure builds table variables and then counts a set operation on them:

```dax
VAR CurrentCustomers = VALUES(Sales[CustomerKey])
VAR PriorDates = DATEADD('Date'[Date], -1, MONTH)
VAR PriorCustomers =
    CALCULATETABLE(
        VALUES(Sales[CustomerKey]),
        PriorDates,
        REMOVEFILTERS('Date')
    )
```

## Things to know

- **Use the key from the fact.** `VALUES(Sales[CustomerKey])` holds only customers with orders in the filter context. `VALUES(Customer[CustomerKey])` would hold every customer, active or not.
- **Why PriorDates and REMOVEFILTERS('Date').** A variable is evaluated in the filter context where it's defined. So PriorDates holds the March dates shifted back to February while the March filter still applies. The visual also filters Year Month, and a filter on the Date column overwrites only the Date column. Without REMOVEFILTERS the Year Month filter for March would stay and hide the February dates.
- **The measures want one month.** They check `HASONEVALUE('Date'[Year Month])` and return blank at quarter, year and total level. A quarter shifted by one month overlaps itself, so those numbers would mislead. At the day level they compare a day with the same day a month earlier, which is rarely what you want.
- **Set operations compare by position.** INTERSECT and EXCEPT match rows column by column, so both tables must have the same columns in the same order. EXCEPT is not symmetric. Swap the arguments and you get lost customers instead of new ones.
- **New means new since last month.** A customer who comes back after a gap counts as new. Contoso in April is an example. For first-ever customers, compare with all earlier dates instead of last month (see the next steps).
- **Blank means none.** COUNTROWS of an empty table returns blank. So Retained, New and Lost show blank when the count is zero. Retention Rate adds 0 to the retained count so that a month with no retained customers shows 0.00%, not blank.
- **Classic time intelligence wants a proper date table.** DATEADD on a date column needs a date table with unique dates, no gaps and full years. Mark Date as the date table after you copy it in. This one covers all of 2025 and 2026, so January 2026 can look back to December 2025.

## Sample totals to check

Who ordered when (orders in brackets):

| Month | Customers active |
| --- | --- |
| Jan 2026 | Adatum (2), Contoso, Fabrikam |
| Feb 2026 | Adatum, Contoso, Northwind |
| Mar 2026 | Adatum, Tailspin |
| Apr 2026 | Adatum, Contoso, Tailspin (2) |

Table visual with Year Month on rows:

| Year Month | Order Count | Active | Prior Month | Retained | New | Lost | Retention Rate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Jan 2026 | 4 | 3 | (blank) | (blank) | 3 | (blank) | (blank) |
| Feb 2026 | 3 | 3 | 3 | 2 | 1 | 1 | 66.67% |
| Mar 2026 | 2 | 2 | 3 | 1 | 1 | 2 | 33.33% |
| Apr 2026 | 4 | 3 | 2 | 2 | 1 | (blank) | 100.00% |
| May 2026 | (blank) | (blank) | 3 | (blank) | (blank) | 3 | 0.00% |

How each row works:

- Feb: Adatum and Contoso stay. Northwind is new. Fabrikam is lost. 2 of 3 kept.
- Mar: Adatum stays. Tailspin is new. Contoso and Northwind are lost. 1 of 3 kept.
- Apr: Adatum and Tailspin stay. Contoso is back, so it counts as new. Nobody is lost. 2 of 2 kept.
- May: no orders, so all three April customers are lost.

Two checks hold in every month. Active = Retained + New. Prior Month = Retained + Lost.

At other grains:

| Period | Order Count | Active Customers | Retention measures |
| --- | --- | --- | --- |
| Q1 2026 | 9 | 5 | (blank) |
| Q2 2026 | 4 | 3 | (blank) |
| 2026 | 13 | 5 | (blank) |

Months in 2025 and from June 2026 on show blank for every measure.

## Files

- `tables/Sales.tmdl` (the measures)
- `tables/Customer.tmdl`, `tables/Date.tmdl`
- `relationships.tmdl`

## Next steps when you adapt it

- Swap each partition's sample rows for your source (a lakehouse or warehouse table).
- For quarter-over-quarter retention, change the check to a single quarter and use `DATEADD('Date'[Date], -1, QUARTER)`.
- For first-ever customers, set PriorDates to every date before the period starts. Use `VAR PeriodStart = MIN('Date'[Date])` and then `FILTER(ALL('Date'[Date]), 'Date'[Date] < PeriodStart)` in place of DATEADD.
- Test the measures in DAX query view with `EVALUATE SUMMARIZECOLUMNS('Date'[Year Month], "Retained", [Retained Customers])` before you build visuals.
- For period comparisons on a single measure, see the time intelligence calculation group in T10.

## Sources

- [VALUES](https://learn.microsoft.com/en-us/dax/values-function-dax)
- [CALCULATETABLE](https://learn.microsoft.com/en-us/dax/calculatetable-function-dax)
- [DATEADD](https://learn.microsoft.com/en-us/dax/dateadd-function-dax)
- [INTERSECT](https://learn.microsoft.com/en-us/dax/intersect-function-dax)
- [EXCEPT](https://learn.microsoft.com/en-us/dax/except-function-dax)
- [DIVIDE](https://learn.microsoft.com/en-us/dax/divide-function-dax)
- [HASONEVALUE](https://learn.microsoft.com/en-us/dax/hasonevalue-function-dax)
- [Use variables to improve your DAX formulas](https://learn.microsoft.com/en-us/dax/best-practices/dax-variables)
- [Design guidance for date tables in Power BI Desktop](https://learn.microsoft.com/en-us/power-bi/guidance/model-date-tables)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
