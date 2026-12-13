# Capstone: enterprise retail model from raw extracts to regional security

Larkspur Home & Garden, a made-up chain of eight stores in four regions, wants one semantic model for sales, stock and promotions. The till extracts arrive resent, with lines missing a quantity or price, store codes typed by hand, walk-in sales with no customer and codes the master data doesn't have. Finance wants year-to-date sales against last year, operations wants closing stock, and each regional manager may see only their own region.

## What you'll do

Profile and clean the extracts, build a star schema with surrogate keys and special members, document the semantic model's date table, relationships and regional roles, and prove what its DAX measures and roles return.

## The data

The extracts sit next to build_model.py, and the starter loads each one into DuckDB as a `src_` table:

- sales_lines.csv: one row per till line from 2025-01-01 to 2026-06-30, with store, product, customer, quantity, unit price, promotion code and discount. Returns have a negative quantity and are real sales lines.
- inventory_snapshots.csv: units on hand per store and product on the last day of each month.
- stores.csv, products.csv, customers.csv and promotions.csv: the master data. customers.csv can send a customer again with a newer `updated_at`.
- users.csv and region_access.csv: who is in which role, and which regions each user is mapped to.

The data is made up and the same every time.

## Step 1: profile and clean

Find the problems before you model anything, decide what happens to each, and count it in out/findings.json:

- `duplicate_lines_removed`: exact copies of a line, resent by the tills. Keep one.
- `rejected_missing_quantity` and `rejected_missing_price`: a line with no quantity, or with a quantity but no price, can't be valued and stays out of fact_sales.
- `store_codes_cleaned`: kept lines whose store code changes when it's trimmed and upper-cased.
- `lines_missing_customer`, `lines_unknown_customer`, `lines_unknown_product`: kept lines with no customer, with a customer customers.csv doesn't have, and with a product products.csv doesn't have. These lines stay in the model.
- `customer_duplicates_removed`: extra rows in customers.csv. Keep each customer's newest row.

## Step 2: the star schema

Write each table to model/ as parquet with the columns build_model.py lists. Every dimension has a surrogate key of your choice, plus these special rows: dim_product has Unknown (-1), dim_customer has Missing (0, for walk-in sales) and Unknown (-1), and dim_promotion has No promotion (0). fact_sales has one row per line that can be valued, with net_amount = quantity × unit_price − discount_amount and every key filled. fact_inventory has one row per snapshot date, store and product. dim_date has every day from 1 January 2025 to 31 December 2026, with date_key as yyyymmdd.

## Step 3: the measures

measures.dax has the model's measures. Finish the TODOs: Promo Sales %, Sales YTD, Sales PY YTD, Sales YoY % and Closing Units, and the Regional role. Nothing runs DAX here, so build_model.py works out what each measure returns and writes it to out/measures.json, money to 2 decimal places and percentages as fractions to 4:

- `base`: `sales_total` (no filter), `sales_2025`, `units_2025`, `returns_2025` and `promo_share_2025` (year 2025), and `sales_unknown_product` (the Unknown product).
- `time_intelligence`: `sales_ytd_2026_06`, `sales_py_ytd_2026_06` and `yoy_pct_2026_06` with June 2026 in context, and `sales_ytd_2025_12_north` with December 2025 and the North region.
- `inventory`: Closing Units with June 2026 (`closing_units_2026_06`), Q4 2025 (`closing_units_2025_q4`), the year 2026 (`closing_units_2026`), and 2025 with the North region (`closing_units_2025_north`) in context.

## Step 4: the roles

The model has two roles on dim_store. Regional keeps the regions region_access.csv maps to the signed-in user. Head office has no filter. users.csv says who is in which; a user can be in both, or in neither. For each user, write to out/rls.json under `users.<name before the @>` how many stores they see (`stores`) and Sales YTD at June 2026 as they see it (`sales_2026_ytd`).

## Step 5: document the model

out/model.json documents the semantic model: `date_table` (`table`, `column`), `relationships` (each with `from_table`, `from_column`, `to_table`, `to_column`, `cardinality` as many_to_one, `cross_filter` as single or both, and `active`) and `rls_roles` (each with `name`, `table` and `filter`). Then write your findings report to out/findings.md: what you found, what you did about each problem, and the headline numbers.

## Your portfolio

Keep these when you finish: build_model.py (your SQL), measures.dax with the TODOs done, the model/ tables, and out/model.json, out/findings.json, out/findings.md, out/measures.json and out/rls.json. Nothing here is an answer key: it's your model and your write-up.

## How it runs here

build_model.py runs on this PC with Python and DuckDB, in its own folder with the extracts beside it. Check my work runs it in a fresh folder, then reads the tables and files it wrote. Nothing is built in Fabric or Power BI.

## Before you start

- E11

## What this run proves

- Your script ran on this PC and the star schema it wrote has the right rows: a full date table, one row per member with unique surrogate keys, special members for missing and unknown values, and facts at their grain with every key filled.
- Your data-quality counts, the numbers you report for each measure (base, time intelligence and closing stock) and what each user sees under the roles all match the reference answer on the same extracts.
- Your model document has the date table, eight active single-direction many-to-one relationships, no relationship from the mapping table, and the two roles on dim_store.

## What it doesn't prove

- The DAX text itself isn't run: measures.dax is kept for your portfolio and for a later DAX lab, and only the numbers your script computes for each measure are checked.
- Row-level security isn't enforced anywhere: rls.json is your prediction of what each user sees, checked against the reference, and no role or member is set in a semantic model.
- Nothing is built in Fabric or Power BI: no lakehouse, warehouse, semantic model or report, and no Direct Lake or import refresh.
- Your findings report is checked only for being there; nobody reads its wording.
- Performance and storage: the tables are small, and no query plan or model size is checked.

## Sources

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/power-bi/guidance/star-schema)
- [Dimensional modeling in Fabric Data Warehouse: dimension tables](https://learn.microsoft.com/fabric/data-warehouse/dimensional-modeling-dimension-tables)
- [Dimensional modeling in Fabric Data Warehouse: fact tables](https://learn.microsoft.com/fabric/data-warehouse/dimensional-modeling-fact-tables)
- [Model relationships in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-relationships-understand)
- [Set and use date tables in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-date-tables)
- [Row-level security (RLS) with Power BI](https://learn.microsoft.com/power-bi/enterprise/service-admin-rls)
- [Using the data profiling tools](https://learn.microsoft.com/power-query/data-profiling-tools)
- [TOTALYTD](https://learn.microsoft.com/dax/totalytd-function-dax), [SAMEPERIODLASTYEAR](https://learn.microsoft.com/dax/sameperiodlastyear-function-dax), [LASTNONBLANK](https://learn.microsoft.com/dax/lastnonblank-function-dax) and [DIVIDE](https://learn.microsoft.com/dax/best-practices/dax-divide-function-operator)
