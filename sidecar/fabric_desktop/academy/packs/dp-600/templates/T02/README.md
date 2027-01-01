# T02 Financial reporting semantic model

Objectives 3.1.2 (Implement a star schema for a semantic model) and 3.1.5 (Implement calculation groups, dynamic format strings and field parameters). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

A small profit and loss model with actuals and budget:

- **GL** (fact): one row per posting, by posting date, account and cost center. Amounts are stored as positive natural balances.
- **Budget** (fact): one row per month, account and cost center. MonthStart holds the first day of the month, so Budget relates to Date[Date] with a normal one-to-many relationship.
- **Account** (dimension): flattened from category, subcategory and account, so the Account Hierarchy spans Category > Subcategory > Account. Account Type says Revenue or Expense. Sign is +1 for revenue and -1 for expense. Category Order sorts Revenue above Operating Expense.
- **Cost Center** and **Date** (dimensions). Date covers every day of 2026.
- Four measures in the Finance display folder:
  - **Actual** multiplies each GL amount by its account's Sign. Revenue adds and expense subtracts, so the grand total is net income.
  - **Budget** does the same for the Budget table. It returns blank when a single day is in the filter, as Learn advises for higher grain facts.
  - **Variance** is Actual minus Budget. Positive means favorable for both revenue and expense lines.
  - **Variance %** is Variance divided by the absolute Budget. An expense line keeps the sign of its variance that way.
- Key and amount columns are hidden, so reports summarize through the measures. Every relationship filters one way, from dimension to fact.

This template has no calculation group. To add time intelligence to Actual and Budget at once, add the calculation group in T10.

## Sample totals to check

| Row | Actual | Budget | Variance | Variance % |
| --- | --- | --- | --- | --- |
| Total (net income) | 950.00 | 800.00 | 150.00 | 18.8% |
| Revenue | 2,750.00 | 2,700.00 | 50.00 | 1.9% |
| Operating Expense | -1,800.00 | -1,900.00 | 100.00 | 5.3% |
| Jan | 450.00 | 400.00 | 50.00 | 12.5% |
| Feb | 500.00 | 400.00 | 100.00 | 25.0% |
| Salaries | -1,310.00 | -1,300.00 | -10.00 | -0.8% |
| Cloud Hosting | -90.00 | -200.00 | 110.00 | 55.0% |
| Cost Center Sales | 1,950.00 | 1,900.00 | 50.00 | 2.6% |
| Cost Center Operations | -1,000.00 | -1,100.00 | 100.00 | 9.1% |

GL revenue is 1,000 + 300 + 1,200 + 250 = 2,750. GL expense is 400 + 250 + 200 + 400 + 260 + 200 + 90 = 1,800. Each budget month is 1,100 + 250 revenue and 400 + 250 + 200 + 100 expense, so 400 net. Variance % for the total is 150 / 800 = 18.75%, which shows as 18.8%.

## Files

- `tables/GL.tmdl`, `tables/Budget.tmdl`
- `tables/Account.tmdl`, `tables/Cost Center.tmdl`, `tables/Date.tmdl`
- `relationships.tmdl`

## Next steps when you adapt it

- Swap each partition's sample rows for your GL and budget sources.
- If your GL stores debits positive and credits negative, change Sign so each account type still reads the way finance expects. Check the totals against a trial balance.
- Mark Date as the date table in Power BI Desktop. Extend it to cover every year your facts hold.
- Add a balance sheet with a separate measure. Balances need a closing balance, not a sum over time.
- Add time intelligence with T10 and currency formats with T48.

## Sources

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema)
- [Many-to-many relationship guidance (relate higher grain facts)](https://learn.microsoft.com/en-us/power-bi/guidance/relationships-many-to-many)
- [Model relationships in Power BI Desktop](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-relationships-understand)
- [Set and use date tables in Power BI Desktop](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-date-tables)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
