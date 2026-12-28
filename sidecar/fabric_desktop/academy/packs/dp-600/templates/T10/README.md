# T10 Time intelligence calculation group

Objective 3.1.5 (Implement calculation groups, dynamic format strings and field parameters). Native local: TMDL files you copy into the definition folder of a Power BI project (PBIP). Nothing runs here, and the DAX in it isn't evaluated by KratosForge.

## What's in it

- **Time Intelligence** (calculation group, precedence 20): one column, Time Calculation, with seven calculation items in this order: Current, MTD, QTD, YTD, PY, YoY and YoY %.
- Every item uses SELECTEDMEASURE(), which stands in for the measure in context. So one set of items works for both Sales Amount and Order Count.
- **YoY %** has a format string expression (`formatStringDefinition`) of `"#,##0.00%"`. The other items keep the format of the measure they apply to.
- The Ordinal column sorts the items, and each item's `ordinal` sets its place.
- **Date** and **Sales**: a minimal date table and fact so the group stands alone. Sales has two explicit measures, Sales Amount and Order Count.

## Things to know

- **Mark Date as the date table.** The items use classic time intelligence functions (DATESMTD, DATESQTD, DATESYTD and SAMEPERIODLASTYEAR). Learn says these need a marked date table. The date column must be unique, have no blanks and no missing dates, and span full years. This Date table covers all of 2025 and 2026.
- **Discourage implicit measures must be on.** Calculation items don't apply to implicit measures, only to explicit measures. When you add a calculation group in Power BI Desktop, it asks you to turn this model property on. If you paste these files instead, turn it on in the model's properties.
- **Items apply to explicit measures only.** Drag a column into a visual and let Power BI sum it, and the calculation group does nothing to it. That's why both measures here are explicit and the numeric columns are hidden.
- **Precedence** sets the order when a model has more than one calculation group. The group with the higher number is applied as broadly as possible. Its SELECTEDMEASURE() wraps the lower group's item, which wraps the measure. Only the highest-precedence group's dynamic format string is applied.
- Once a model has a calculation group, Power BI reports treat every measure as the variant data type.
- An item applies only when a single item of its group is in the filter context.
- At the Year level, MTD and QTD show blank. DATESMTD and DATESQTD use the last date in context, which is December 31, and this sample has no December sales.

## Sample totals to check

Matrix with Year and Month on rows, Time Calculation on columns and Sales Amount as the value, filtered to 2026:

| Period | Current | MTD | QTD | YTD | PY | YoY | YoY % |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Jan 2026 | 150.00 | 150.00 | 150.00 | 150.00 | 100.00 | 50.00 | 50.00% |
| Feb 2026 | 200.00 | 200.00 | 350.00 | 350.00 | 160.00 | 40.00 | 25.00% |
| Mar 2026 | (blank) | (blank) | 350.00 | 350.00 | (blank) | (blank) | (blank) |
| Apr 2026 | 70.00 | 70.00 | 70.00 | 420.00 | 50.00 | 20.00 | 40.00% |
| 2026 | 420.00 | (blank) | (blank) | 420.00 | 310.00 | 110.00 | 35.48% |

The same columns with Order Count:

| Period | Current | PY | YoY | YoY % |
| --- | --- | --- | --- | --- |
| Feb 2026 | 2 | 1 | 1 | 100.00% |
| 2026 | 4 | 3 | 1 | 33.33% |

Sales in 2025 are 100 (Jan), 160 (Feb) and 50 (Apr), so 310 in all. Sales in 2026 are 150 (Jan), 120 and 80 (Feb) and 70 (Apr), so 420 in all. Mar 2026 has no sales, so only QTD and YTD show a value there. May to Dec also appear, with YTD 420.00 and (in May and Jun) QTD 70.00.

## Files

- `tables/Time Intelligence.tmdl`
- `tables/Date.tmdl`, `tables/Sales.tmdl`
- `relationships.tmdl`

## Next steps when you adapt it

- If your model already has a date table, keep only `tables/Time Intelligence.tmdl`. Change `'Date'[Date]` in each item to your table and column.
- Mark your date table and turn on Discourage implicit measures before you test.
- Add PY YTD with `CALCULATE(SELECTEDMEASURE(), SAMEPERIODLASTYEAR('Date'[Date]), 'Time Intelligence'[Time Calculation] = "YTD")`.
- Use one item in a measure with `CALCULATE([Sales Amount], 'Time Intelligence'[Time Calculation] = "YoY %")`.
- For dynamic format strings on single measures, see T48.

## Sources

- [Create calculation groups](https://learn.microsoft.com/en-us/power-bi/transform-model/calculation-groups)
- [Calculation groups](https://learn.microsoft.com/en-us/analysis-services/tabular-models/calculation-groups)
- [Set and use date tables in Power BI Desktop](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-date-tables)
- [Design guidance for date tables in Power BI Desktop](https://learn.microsoft.com/en-us/power-bi/guidance/model-date-tables)
- [Tabular Model Definition Language (TMDL)](https://learn.microsoft.com/en-us/analysis-services/tmdl/tmdl-overview)
