# Capstone: FP&A model with a fiscal calendar, currencies and a calculation group

Aldergrove Instruments, a made-up instrument maker, closes its books in USD, EUR and GBP on a July to June fiscal year. Finance has closed December 2025, half-way through FY2026, and the CFO wants one model for the board pack: actuals against last year and budget, a full-year outlook from the Q2 forecast, headcount and cash, by any level of the org, without a separate measure for every combination.

## What you'll do

Enrich the data with a fiscal calendar and a flattened org hierarchy, bring actuals, budget and forecast into USD at the right rates, and prove what a time intelligence calculation group returns, including on semi-additive measures, and which format string each cell gets.

## The data

The extracts sit next to build_fpa_model.py, and the starter loads each one into DuckDB as a `src_` table with every column as text:

- gl_actuals.csv: ledger postings from July 2024 to December 2025, in each entity's currency. A month can have several postings for the same cost centre and account, including corrections.
- budget.csv (FY2026) and forecast.csv (version FC-Q2, January to June 2026): already in USD, one row per month end, cost centre and account.
- fx_rates.csv: each month's average and closing rate to USD for EUR and GBP. USD isn't listed: its rate is 1.
- headcount.csv and cash_balances.csv: month-end snapshots, headcount per cost centre and cash per entity in local currency.
- org.csv (parent-child), cost_center_entities.csv and accounts.csv (Revenue and Expense accounts).

Finance's rules: the fiscal year runs 1 July to 30 June and is named for the year it ends in. P&L amounts convert at the average rate of the month they're posted in; balances convert at the month-end closing rate. The data is made up and the same every time.

## Step 1: enrich the calendar and the org

Build dim_date from 1 July 2024 to 30 June 2026 with fiscal_year (`FY2026`), fiscal_month_no (July is 1) and fiscal_quarter (`Q1`). Write out/calendar.json with `fiscal_year`, `fiscal_month_no` and `fiscal_quarter` under each of these dates: `2024-07-01`, `2025-06-30`, `2025-12-31`, `2026-01-01` and `2026-04-15`.

Flatten org.csv into dim_org with level1 to level4 and their codes. The hierarchy is ragged: when a member's path is shorter than four levels, the missing levels repeat the member.

## Step 2: the facts in USD

fact_finance has one row per scenario (Actual, Budget, Forecast), month end, cost centre and account, with amount_usd. fact_headcount and fact_cash keep one snapshot per month end, cash in USD at the closing rate.

## Step 3: the calculation group

model.dax has the base measures and a calculation group, Time Intelligence, with eight items: Current, FYTD, PY FYTD, YoY %, Budget FYTD, Var to Budget, Var to Budget % and FY Outlook. Finish the TODOs. Nothing runs DAX here, so build_fpa_model.py works out what each item returns with December 2025 in context and the whole company selected, and writes it to out/measures.json, money in USD to 2 decimal places and percentages as fractions to 4:

- `revenue` and `opex`: `month`, `fytd`, `py_fytd`, `yoy_pct`, `budget_fytd`, `var_budget`, `var_budget_pct` and `fy_outlook`.
- `headcount` and `cash`: `month`, `fytd`, `py_fytd` and `yoy_pct`.
- `by_org`: FYTD `products_revenue_fytd` (level 2 Products), `services_revenue_fytd` (level 2 Services), `engineering_opex_fytd` (level 3 Engineering) and `ceo_office_opex_fytd` (level 4 Office of the CEO).
- `currency`: FYTD revenue for `field_service_revenue_fytd` (SVC-FLD) and `training_revenue_fytd` (SVC-TRN), and `cash_de_2025_12`, ALD-DE's cash at 31 December 2025.

## Step 4: format strings and the model document

Revenue and Opex have a dynamic format string: `$#,0.0,,"M"` when the value's absolute size is at least 1,000,000, otherwise `$#,0,"K"`. Headcount's format is `#,0` and Cash's is `$#,0.0,,"M"`. YoY % and Var to Budget % have the format string expression `0.0%`; the other items have none. Write the format string each of these cells ends up with to out/formats.json, under the same names as in measures.json: revenue `month`, `fytd`, `yoy_pct`, `var_budget` and `var_budget_pct`; opex `month`, `fytd` and `var_budget`; headcount `fytd` and `yoy_pct`; cash `month`.

Then document the model in out/model.json: `discourage_implicit_measures`, `date_table` (`table`, `column`, `fiscal_year_end` as `6-30`), `measures` (each with `name`, and `semi_additive` or `format_string_expression` set to true where it applies) and `calculation_groups` (each with `name`, `column`, `precedence` and `items`, every item with `name`, `ordinal` and `format_string`, null when it has none). The calculation group's precedence is 20. Finally, write your variance commentary for the board pack to out/findings.md.

## Your portfolio

Keep these when you finish: build_fpa_model.py (your SQL), model.dax with the TODOs done, the model/ tables, and out/model.json, out/measures.json, out/formats.json, out/calendar.json and out/findings.md. Nothing here is an answer key: it's your model and your commentary.

## How it runs here

build_fpa_model.py runs on this PC with Python and DuckDB, in its own folder with the extracts beside it. Check my work runs it in a fresh folder, then reads the tables and files it wrote. Nothing is built in Fabric or Power BI.

## What this run proves

- Your script ran on this PC and wrote a date table with the right fiscal year, month and quarter for each sample date, an org dimension with every level filled, and facts at their grain with every scenario in USD.
- The numbers you report for each calculation item on Revenue, Opex, Headcount and Cash, the org totals and the converted amounts match the reference answer on the same extracts.
- The format string you give each cell and your model document match the model the lesson describes.

## What it doesn't prove

- The DAX text itself isn't run: model.dax is kept for your portfolio and for a later DAX lab, and only the numbers and format strings your script reports are checked.
- No calculation group, dynamic format string or semantic model is created in Power BI or Fabric, and nothing checks how a visual shows a formatted value.
- Field parameters, which the same objective lists, aren't part of this capstone.
- Your variance commentary is checked only for being there; nobody reads its wording.
- Accounting judgment beyond the rules the lesson gives: which rate to use is stated, not asked.

## Sources

- [Create calculation groups](https://learn.microsoft.com/power-bi/transform-model/calculation-groups)
- [Calculation groups in Analysis Services tabular models](https://learn.microsoft.com/analysis-services/tabular-models/calculation-groups)
- [Create dynamic format strings for measures](https://learn.microsoft.com/power-bi/create-reports/desktop-dynamic-format-strings)
- [Dimensional modeling in Fabric Data Warehouse: fact tables](https://learn.microsoft.com/fabric/data-warehouse/dimensional-modeling-fact-tables)
- [Dimensional modeling in Fabric Data Warehouse: dimension tables](https://learn.microsoft.com/fabric/data-warehouse/dimensional-modeling-dimension-tables)
- [DATESYTD](https://learn.microsoft.com/dax/datesytd-function-dax), [SAMEPERIODLASTYEAR](https://learn.microsoft.com/dax/sameperiodlastyear-function-dax) and [LASTNONBLANK](https://learn.microsoft.com/dax/lastnonblank-function-dax)
- [Understanding functions for parent-child hierarchies in DAX](https://learn.microsoft.com/dax/understanding-functions-for-parent-child-hierarchies-in-dax)
