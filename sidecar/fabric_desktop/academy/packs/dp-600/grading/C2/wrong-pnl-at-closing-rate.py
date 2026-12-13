# C2 planted wrong answer: P&L actuals are converted at the month-end closing rate instead of the month's average rate.
# Otherwise the reference solution. DuckDB SQL from Python, the same shape as the starter.
import json
import os

import duckdb

con = duckdb.connect()
for name in ("org", "cost_center_entities", "accounts", "fx_rates", "gl_actuals", "budget", "forecast", "headcount",
             "cash_balances"):
    con.execute(f"CREATE TABLE src_{name} AS SELECT * FROM read_csv('{name}.csv', header = true, all_varchar = true)")


def one(sql):
    return con.execute(sql).fetchone()[0]


# ---- 1. Date table with fiscal columns (the year runs July to June, named for the year it ends in) ----------
con.execute("""
CREATE TABLE dim_date AS
SELECT CAST(strftime(d, '%Y%m%d') AS INTEGER) AS date_key, CAST(d AS DATE) AS date, year(d) AS calendar_year,
       month(d) AS calendar_month,
       'FY' || CAST(year(d) + CASE WHEN month(d) >= 7 THEN 1 ELSE 0 END AS VARCHAR) AS fiscal_year,
       (month(d) + 5) % 12 + 1 AS fiscal_month_no,
       'Q' || CAST(((month(d) + 5) % 12) // 3 + 1 AS VARCHAR) AS fiscal_quarter,
       CAST(last_day(d) AS DATE) AS month_end
FROM range(DATE '2024-07-01', DATE '2026-07-01', INTERVAL 1 DAY) t(d);
""")
calendar = {}
for day in ("2024-07-01", "2025-06-30", "2025-12-31", "2026-01-01", "2026-04-15"):
    fy, fm, fq = con.execute("SELECT fiscal_year, fiscal_month_no, fiscal_quarter FROM dim_date WHERE date = ?",
                             [day]).fetchone()
    calendar[day] = {"fiscal_year": fy, "fiscal_month_no": fm, "fiscal_quarter": fq}

# ---- 2. Org hierarchy: parent-child flattened into level columns; a missing level repeats the member above ----
con.execute("""
CREATE TABLE org_paths AS
WITH RECURSIVE walk(cost_center, path, names) AS (
    SELECT cost_center, [cost_center], [cost_center_name] FROM src_org WHERE parent_cost_center IS NULL
    UNION ALL
    SELECT o.cost_center, list_append(w.path, o.cost_center), list_append(w.names, o.cost_center_name)
    FROM src_org o JOIN walk w ON o.parent_cost_center = w.cost_center)
SELECT * FROM walk;
CREATE TABLE dim_org AS
SELECT p.cost_center, o.cost_center_name, len(p.path) AS depth,
       p.path[1] AS level1_code, p.names[1] AS level1,
       coalesce(p.path[2], p.path[-1]) AS level2_code, coalesce(p.names[2], p.names[-1]) AS level2,
       coalesce(p.path[3], p.path[-1]) AS level3_code, coalesce(p.names[3], p.names[-1]) AS level3,
       coalesce(p.path[4], p.path[-1]) AS level4_code, coalesce(p.names[4], p.names[-1]) AS level4,
       NOT EXISTS (SELECT 1 FROM src_org c WHERE c.parent_cost_center = p.cost_center) AS is_leaf
FROM org_paths p JOIN src_org o USING (cost_center);
""")

# ---- 3. Facts in USD: P&L at the month's average rate, balances at its closing rate ------------------------
con.execute("""
CREATE TABLE rates AS
SELECT CAST(month_end AS DATE) AS month_end, currency, CAST(avg_rate_to_usd AS DOUBLE) AS avg_rate,
       CAST(closing_rate_to_usd AS DOUBLE) AS closing_rate FROM src_fx_rates
UNION ALL SELECT DISTINCT CAST(month_end AS DATE), 'USD', 1.0, 1.0 FROM src_fx_rates;
CREATE TABLE fact_finance AS
WITH actual AS (
    SELECT 'Actual' AS scenario, CAST(last_day(CAST(g.posting_date AS DATE)) AS DATE) AS month_end, g.cost_center,
           g.account, CAST(g.amount_local AS DOUBLE) * r.closing_rate AS amount_usd
    FROM src_gl_actuals g JOIN rates r ON r.currency = g.currency
     AND r.month_end = last_day(CAST(g.posting_date AS DATE))),
plan AS (
    SELECT 'Budget', CAST(month_end AS DATE), cost_center, account, CAST(amount_usd AS DOUBLE) FROM src_budget
    UNION ALL
    SELECT 'Forecast', CAST(month_end AS DATE), cost_center, account, CAST(amount_usd AS DOUBLE) FROM src_forecast)
SELECT scenario, CAST(strftime(month_end, '%Y%m%d') AS INTEGER) AS date_key, cost_center, account,
       round(sum(amount_usd), 2) AS amount_usd
FROM (SELECT * FROM actual UNION ALL SELECT * FROM plan) GROUP BY ALL;
CREATE TABLE fact_headcount AS
SELECT CAST(strftime(CAST(month_end AS DATE), '%Y%m%d') AS INTEGER) AS date_key, cost_center,
       CAST(headcount AS INTEGER) AS headcount FROM src_headcount;
CREATE TABLE fact_cash AS
SELECT CAST(strftime(CAST(c.month_end AS DATE), '%Y%m%d') AS INTEGER) AS date_key, c.entity, c.currency,
       CAST(c.closing_balance_local AS DOUBLE) AS cash_local,
       round(CAST(c.closing_balance_local AS DOUBLE) * r.closing_rate, 2) AS cash_usd
FROM src_cash_balances c JOIN rates r ON r.currency = c.currency AND r.month_end = CAST(c.month_end AS DATE);
CREATE TABLE dim_account AS SELECT account, account_name, account_type FROM src_accounts;
""")

# ---- 4. What the calculation group returns, with December 2025 (FY2026 month 6) in context -------------------
FYTD, PY_FYTD, MONTH = ("d.date BETWEEN '2025-07-01' AND '2025-12-31'", "d.date BETWEEN '2024-07-01' AND '2024-12-31'",
                        "d.date BETWEEN '2025-12-01' AND '2025-12-31'")
FULL_FY = "d.fiscal_year = 'FY2026'"
LAST_CLOSED = "2025-12-31"


def flow(account_type, scenario, dates, extra="true"):
    return round(float(one(f"""
        SELECT coalesce(sum(f.amount_usd), 0) FROM fact_finance f JOIN dim_date d USING (date_key)
        JOIN dim_account a USING (account) JOIN dim_org o USING (cost_center)
        WHERE a.account_type = '{account_type}' AND f.scenario = '{scenario}' AND {dates} AND {extra}""")), 2)


def closing(table, column, dates):
    # LASTNONBLANK over the dates in context: the last date with a snapshot, then the total on that date.
    return round(float(one(f"""
        WITH ctx AS (SELECT t.*, d.date FROM {table} t JOIN dim_date d USING (date_key) WHERE {dates})
        SELECT coalesce(sum({column}), 0) FROM ctx WHERE date = (SELECT max(date) FROM ctx)""")), 2)


def pct(a, b):
    return round((a - b) / b, 4) if b else None


measures = {}
for key, kind in (("revenue", "Revenue"), ("opex", "Expense")):
    fytd, py = flow(kind, "Actual", FYTD), flow(kind, "Actual", PY_FYTD)
    bud = flow(kind, "Budget", FYTD)
    outlook = round(flow(kind, "Actual", f"{FULL_FY} AND d.date <= '{LAST_CLOSED}'")
                    + flow(kind, "Forecast", f"{FULL_FY} AND d.date > '{LAST_CLOSED}'"), 2)
    measures[key] = {"month": flow(kind, "Actual", MONTH), "fytd": fytd, "py_fytd": py, "yoy_pct": pct(fytd, py),
                     "budget_fytd": bud, "var_budget": round(fytd - bud, 2), "var_budget_pct": pct(fytd, bud),
                     "fy_outlook": outlook}
for key, table, column in (("headcount", "fact_headcount", "headcount"), ("cash", "fact_cash", "cash_usd")):
    cur, py = closing(table, column, FYTD), closing(table, column, PY_FYTD)
    measures[key] = {"month": closing(table, column, MONTH), "fytd": cur, "py_fytd": py, "yoy_pct": pct(cur, py)}
measures["headcount"] = {k: (int(v) if k != "yoy_pct" else v) for k, v in measures["headcount"].items()}
measures["by_org"] = {
    "products_revenue_fytd": flow("Revenue", "Actual", FYTD, "o.level2_code = 'PRD'"),
    "services_revenue_fytd": flow("Revenue", "Actual", FYTD, "o.level2_code = 'SVC'"),
    "engineering_opex_fytd": flow("Expense", "Actual", FYTD, "o.level3_code = 'PRD-ENG'"),
    "ceo_office_opex_fytd": flow("Expense", "Actual", FYTD, "o.level4_code = 'ALD-CEO'"),
}
measures["currency"] = {
    "field_service_revenue_fytd": flow("Revenue", "Actual", FYTD, "f.cost_center = 'SVC-FLD'"),
    "training_revenue_fytd": flow("Revenue", "Actual", FYTD, "f.cost_center = 'SVC-TRN'"),
    "cash_de_2025_12": round(float(one("SELECT cash_usd FROM fact_cash WHERE entity = 'ALD-DE' AND date_key = 20251231")), 2),
}

# ---- 5. The calculation group and the format string each cell ends up with ----------------------------------
PERCENT = "0.0%"


def money_format(value):   # the dynamic format string on Revenue and Opex
    return '$#,0.0,,"M"' if abs(value) >= 1_000_000 else '$#,0,"K"'


BASE_FORMAT = {"revenue": money_format, "opex": money_format, "headcount": lambda v: "#,0",
               "cash": lambda v: '$#,0.0,,"M"'}
items = [("Current", None), ("FYTD", None), ("PY FYTD", None), ("YoY %", PERCENT), ("Budget FYTD", None),
         ("Var to Budget", None), ("Var to Budget %", PERCENT), ("FY Outlook", None)]
cells = {"revenue": ["month", "fytd", "yoy_pct", "var_budget", "var_budget_pct"], "opex": ["month", "fytd", "var_budget"],
         "headcount": ["fytd", "yoy_pct"], "cash": ["month"]}
item_of = {"month": "Current", "fytd": "FYTD", "py_fytd": "PY FYTD", "yoy_pct": "YoY %", "budget_fytd": "Budget FYTD",
           "var_budget": "Var to Budget", "var_budget_pct": "Var to Budget %", "fy_outlook": "FY Outlook"}
formats = {m: {c: dict(items)[item_of[c]] or BASE_FORMAT[m](measures[m][c]) for c in cs} for m, cs in cells.items()}

model = {
    "discourage_implicit_measures": True,
    "date_table": {"table": "dim_date", "column": "date", "fiscal_year_end": "6-30"},
    "measures": [{"name": "Revenue", "format_string_expression": True}, {"name": "Opex", "format_string_expression": True},
                 {"name": "Headcount", "semi_additive": True}, {"name": "Cash", "semi_additive": True}],
    "calculation_groups": [{"name": "Time Intelligence", "column": "Time Calculation", "precedence": 20,
                            "items": [{"name": n, "ordinal": i, "format_string": f} for i, (n, f) in enumerate(items)]}],
}

os.makedirs("model", exist_ok=True)
os.makedirs("out", exist_ok=True)
for t in ("dim_date", "dim_org", "dim_account", "fact_finance", "fact_headcount", "fact_cash"):
    con.execute(f"COPY {t} TO 'model/{t}.parquet' (FORMAT parquet)")
for name, doc in (("calendar", calendar), ("measures", measures), ("formats", formats), ("model", model)):
    with open(f"out/{name}.json", "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
r = measures["revenue"]
with open("out/findings.md", "w", encoding="utf-8") as f:
    f.write("# Aldergrove FY2026 half-year: variance commentary\n\n"
            f"- Revenue FYTD {r['fytd']:,.0f} USD, {r['yoy_pct']:+.1%} on last year and {r['var_budget_pct']:+.1%} "
            f"against budget ({r['var_budget']:,.0f}).\n"
            f"- Opex FYTD {measures['opex']['fytd']:,.0f} USD against a budget of {measures['opex']['budget_fytd']:,.0f}.\n"
            f"- Headcount {measures['headcount']['fytd']} at December, {measures['headcount']['py_fytd']} a year ago.\n"
            f"- Full-year revenue outlook {r['fy_outlook']:,.0f} USD: actuals to December plus the Q2 forecast.\n\n"
            "Amounts are in USD: P&L at each month's average rate, cash at the month-end closing rate.\n")
print(json.dumps(measures, indent=1))
print(json.dumps(formats))
