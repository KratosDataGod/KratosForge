# C2 Aldergrove FP&A model. Run it with Run; check it with Check my work. The lesson says what each output must
# hold. This file is part of your portfolio: keep it with model.dax (finished) and the files it writes.
#
# The extracts sit next to this script: org, cost_center_entities, accounts, fx_rates, gl_actuals, budget,
# forecast, headcount and cash_balances (.csv). They're loaded below as src_<name> tables in DuckDB, every column
# as text so account codes keep their leading digits; cast what you need.
#
# Write, with DuckDB SQL (or Polars or pandas if you prefer):
#   model/dim_date.parquet        date_key (yyyymmdd), date, calendar_year, calendar_month, fiscal_year ('FY2026'),
#                                 fiscal_month_no (1 = July), fiscal_quarter ('Q1'), month_end
#   model/dim_org.parquet         cost_center, cost_center_name, depth, level1_code, level1 ... level4_code, level4,
#                                 is_leaf
#   model/dim_account.parquet     account, account_name, account_type
#   model/fact_finance.parquet    scenario (Actual, Budget, Forecast), date_key (month end), cost_center, account,
#                                 amount_usd
#   model/fact_headcount.parquet  date_key (month end), cost_center, headcount
#   model/fact_cash.parquet       date_key (month end), entity, currency, cash_local, cash_usd
#   out/calendar.json  out/measures.json  out/formats.json  out/model.json  out/findings.md
import json
import os

import duckdb

con = duckdb.connect()
for name in ("org", "cost_center_entities", "accounts", "fx_rates", "gl_actuals", "budget", "forecast", "headcount",
             "cash_balances"):
    con.execute(f"CREATE TABLE src_{name} AS SELECT * FROM read_csv('{name}.csv', header = true, all_varchar = true)")

print(con.sql("SELECT * FROM src_org"))
print(con.sql("SELECT currency, count(*) AS postings FROM src_gl_actuals GROUP BY ALL"))

# 1. dim_date with the fiscal columns, and out/calendar.json for the dates the lesson lists.
# 2. dim_org: the parent-child org flattened into level columns.
# 3. The facts in USD, one row per scenario, month end, cost centre and account.
# 4. out/measures.json: what the calculation group in model.dax returns with December 2025 in context.
# 5. out/formats.json and out/model.json: the format string each cell ends up with, and the model's settings.
# 6. out/findings.md: your variance commentary.

os.makedirs("model", exist_ok=True)
os.makedirs("out", exist_ok=True)
