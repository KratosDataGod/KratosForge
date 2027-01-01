# T19 Inventory balances

Objective 3.1.4 (Write calculations that use DAX variables and functions, such as iterators, table filtering, windowing and information functions). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

A mini model that builds stock balances from movements:

- **Inventory Transaction** (fact): one row per stock movement. TransactionType is Receipt or Issue. Quantity is signed, so receipts are positive and issues are negative. Fifteen rows for two products from January to April 2026.
- **Product** (dimension): Water Bottle and Head Lamp, related one-to-many to the fact.
- **Date** (dimension): every day of 2026, a full year with no gaps.

The measures, in the Inventory display folder:

- **Net Movement** is a plain SUM of the signed quantity. Receipts minus issues for the period.
- **Receipts** and **Issues** split the movement by TransactionType. Issues uses SUMX over the negated quantity, so it shows as a positive number.
- **Balance to Date** is the running balance. It sums every movement on or before the last date in context:

```dax
VAR LastDateInContext = MAX('Date'[Date])
RETURN
    CALCULATE(
        [Net Movement],
        FILTER(ALL('Date'), 'Date'[Date] <= LastDateInContext)
    )
```

- **Opening Balance** uses the same pattern with `< PeriodStart`. So Opening Balance + Receipts - Issues = Balance to Date in every period.
- **Closing Balance (Month)** and **Closing Balance (Year)** move the cutoff to the month end (EOMONTH) or December 31 (DATE). Use them on day rows, or to show the month and year closing side by side.
- **Days of Supply** divides the closing balance by the average daily issues in the period. Average daily issues is Issues divided by the number of days in the period.

## Things to know

- **The variable matters.** MAX('Date'[Date]) is read into LastDateInContext before CALCULATE changes the filter. ALL('Date') then removes every Date filter, including Month and Year, and FILTER keeps the dates up to that cutoff.
- **One measure gives every closing balance.** On a month row, the last date is the month end, so Balance to Date is the month closing. On the year row it's December 31, so it's the year closing. Product filters stay in place, so the balance splits by product and adds up across products.
- **Balances carry forward.** May to December have no movements, but Balance to Date still shows 69 there. Stock doesn't vanish when nothing moves. If you want blanks after the last movement, wrap the measure in a check on the last transaction date.
- **Running sums cost more as history grows.** Every cell scans all earlier movements. With years of movements, a snapshot table can be quicker to read (see below).
- **Days of supply depends on the period.** The year value spreads 211 issues over 365 days, including months with no issues, so it's much higher than any month. Use a fixed trailing window (such as the last 90 days with DATESINPERIOD) if you want a steadier number.

## Transactions or snapshots

T03 builds the same kind of report from a periodic snapshot table. Each approach fits a different source:

- **Transactions (this template)** fit when the source records every receipt and issue. You get receipts, issues and net movement for free, and the balance is always consistent with them. The cost is a running sum over all earlier rows.
- **Snapshots (T03)** fit when the source gives a quantity on hand per day or per month, such as a stock count or a nightly extract. They also fit when there are millions of movements a day but reports only need end-of-day stock levels. Reading a balance is cheap, but you need semi-additive measures (LASTNONBLANKVALUE) and you can't see the movements behind a change.
- You can keep both. Load the transactions, build a daily snapshot from them in the warehouse and point balance reports at the snapshot.

## Sample totals to check

Movements by month, both products together:

| Month | Opening Balance | Receipts | Issues | Net Movement | Balance to Date | Days of Supply |
| --- | --- | --- | --- | --- | --- | --- |
| Jan 2026 | (blank) | 140 | 60 | 80 | 80 | 41.33 |
| Feb 2026 | 80 | 60 | 37 | 23 | 103 | 77.95 |
| Mar 2026 | 103 | 30 | 73 | -43 | 60 | 25.48 |
| Apr 2026 | 60 | 50 | 41 | 9 | 69 | 50.49 |
| May 2026 | 69 | (blank) | (blank) | (blank) | 69 | (blank) |
| Q1 2026 | (blank) | 230 | 170 | 60 | 60 | 31.76 |
| Q2 2026 | 60 | 50 | 41 | 9 | 69 | 153.15 |
| 2026 | (blank) | 280 | 211 | 69 | 69 | 119.36 |

How Days of Supply works out: January is 80 / (60 / 31) = 41.33. February is 103 / (37 / 28) = 77.95. Q2 is 69 / (41 / 91) = 153.15. The year is 69 / (211 / 365) = 119.36.

By product:

| Product | Apr 2026 closing | Apr 2026 Days of Supply | 2026 Receipts | 2026 Issues | 2026 closing | 2026 Days of Supply |
| --- | --- | --- | --- | --- | --- | --- |
| Water Bottle | 45 | 38.57 | 210 | 165 | 45 | 99.55 |
| Head Lamp | 24 | 120.00 | 70 | 46 | 24 | 190.43 |
| Total | 69 | 50.49 | 280 | 211 | 69 | 119.36 |

Month closing by product: Water Bottle is 50, 85, 30 and 45 for January to April. Head Lamp is 30, 18, 30 and 24.

On a day row for February 15, 2026: Balance to Date is 43 (80 - 25 - 12), Closing Balance (Month) is 103 and Closing Balance (Year) is 69. On every month row, Closing Balance (Month) equals Balance to Date and Closing Balance (Year) is 69.

## Files

- `tables/Inventory Transaction.tmdl` (the measures)
- `tables/Product.tmdl`, `tables/Date.tmdl`
- `relationships.tmdl`

## Next steps when you adapt it

- Swap each partition's sample rows for your source (a lakehouse or warehouse table). If your source stores issues as positive numbers, flip the sign in Power Query so Quantity stays signed.
- Add a Warehouse dimension the same way as Product. The balance splits by warehouse with no change to the DAX.
- If your history starts mid-stream, load an opening balance as a receipt on the first day.
- For stock value, add a unit cost column and use SUMX over quantity times cost inside the same patterns.
- For the snapshot approach, see T03. For budget against actual, see T02.

## Sources

- [CALCULATE](https://learn.microsoft.com/en-us/dax/calculate-function-dax)
- [FILTER](https://learn.microsoft.com/en-us/dax/filter-function-dax)
- [ALL](https://learn.microsoft.com/en-us/dax/all-function-dax)
- [SUMX](https://learn.microsoft.com/en-us/dax/sumx-function-dax)
- [EOMONTH](https://learn.microsoft.com/en-us/dax/eomonth-function-dax)
- [DIVIDE](https://learn.microsoft.com/en-us/dax/divide-function-dax)
- [Use variables to improve your DAX formulas](https://learn.microsoft.com/en-us/dax/best-practices/dax-variables)
- [Dimensional modeling in Microsoft Fabric Warehouse: Fact tables](https://learn.microsoft.com/en-us/fabric/data-warehouse/dimensional-modeling-fact-tables)
- [Design guidance for date tables in Power BI Desktop](https://learn.microsoft.com/en-us/power-bi/guidance/model-date-tables)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
