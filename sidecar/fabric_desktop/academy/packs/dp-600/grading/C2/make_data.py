"""C2 data: makes the FP&A extracts in exercises/C2/ from a fixed seed. Grading material, not run by the learner
or the checks: run it by hand (python make_data.py <exercise folder>) only to rebuild the CSVs, then rerun the
reference solution and update the expected numbers in exercise.json.

Aldergrove Instruments is a made-up company with a July to June fiscal year and three entities that book in
USD, EUR and GBP. Actuals are closed to December 2025 (month 6 of FY2026); the budget covers FY2026 and the Q2
forecast covers January to June 2026. Headcount and cash are month-end snapshots.
"""

from __future__ import annotations

import csv
import datetime as dt
import random
import sys
from pathlib import Path

SEED = 6002
ORG = [("ALD", "Aldergrove Instruments", None), ("PRD", "Products", "ALD"), ("SVC", "Services", "ALD"),
       ("COR", "Corporate", "ALD"), ("ALD-CEO", "Office of the CEO", "ALD"), ("PRD-ENG", "Engineering", "PRD"),
       ("PRD-MFG", "Manufacturing", "PRD"), ("PRD-ENG-HW", "Hardware engineering", "PRD-ENG"),
       ("PRD-ENG-FW", "Firmware engineering", "PRD-ENG"), ("SVC-FLD", "Field service", "SVC"),
       ("SVC-TRN", "Training", "SVC"), ("COR-FIN", "Finance", "COR"), ("COR-HR", "People", "COR")]
ENTITY = {"PRD-ENG-HW": ("ALD-US", "USD"), "PRD-ENG-FW": ("ALD-US", "USD"), "PRD-MFG": ("ALD-US", "USD"),
          "SVC-FLD": ("ALD-DE", "EUR"), "SVC-TRN": ("ALD-UK", "GBP"), "COR-FIN": ("ALD-US", "USD"),
          "COR-HR": ("ALD-US", "USD"), "ALD-CEO": ("ALD-US", "USD")}
ACCOUNTS = [("4000", "Product revenue", "Revenue"), ("4100", "Service revenue", "Revenue"),
            ("5000", "Salaries", "Expense"), ("5100", "Travel", "Expense"), ("5200", "Materials", "Expense"),
            ("5300", "Rent and facilities", "Expense")]
# Monthly size per cost centre and account, in local currency.
PLAN = {("PRD-MFG", "4000"): 520_000, ("SVC-FLD", "4100"): 210_000, ("SVC-TRN", "4100"): 60_000,
        ("PRD-MFG", "5200"): 190_000, ("PRD-MFG", "5000"): 85_000, ("PRD-ENG-HW", "5000"): 95_000,
        ("PRD-ENG-FW", "5000"): 70_000, ("PRD-ENG-HW", "5200"): 12_000, ("SVC-FLD", "5000"): 80_000,
        ("SVC-FLD", "5100"): 14_000, ("SVC-TRN", "5000"): 22_000, ("SVC-TRN", "5100"): 3_000,
        ("COR-FIN", "5000"): 40_000, ("COR-HR", "5000"): 30_000, ("COR-FIN", "5300"): 45_000,
        ("ALD-CEO", "5000"): 35_000, ("ALD-CEO", "5100"): 6_000}
HEADS = {"PRD-ENG-HW": 11, "PRD-ENG-FW": 8, "PRD-MFG": 14, "SVC-FLD": 10, "SVC-TRN": 3, "COR-FIN": 5, "COR-HR": 4,
         "ALD-CEO": 3}
RATES = {"EUR": (1.08, 0.004), "GBP": (1.27, 0.005)}   # to USD: start and monthly drift


def months(start: dt.date, end: dt.date) -> list[dt.date]:
    out, d = [], start
    while d <= end:
        nxt = dt.date(d.year + (d.month == 12), d.month % 12 + 1, 1)
        out.append(nxt - dt.timedelta(days=1))
        d = nxt
    return out


def write(folder: Path, name: str, header: list[str], rows: list[list[object]]) -> None:
    with open(folder / name, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(["" if v is None else v for v in r] for r in rows)


def main(folder: Path) -> None:
    rnd = random.Random(SEED)
    actual_months = months(dt.date(2024, 7, 1), dt.date(2025, 12, 31))
    fy26 = months(dt.date(2025, 7, 1), dt.date(2026, 6, 30))

    fx = []
    for i, me in enumerate(months(dt.date(2024, 7, 1), dt.date(2026, 6, 30))):
        for cur, (start, drift) in RATES.items():
            avg = round(start + drift * i + rnd.uniform(-0.01, 0.01), 4)
            fx.append([me.isoformat(), cur, avg, round(avg + rnd.uniform(-0.012, 0.012), 4)])

    gl, doc = [], 70001
    for i, me in enumerate(actual_months):
        season = 1.12 if me.month in (11, 12, 3) else 0.95 if me.month in (7, 8) else 1.0
        growth = 1 + 0.004 * i
        for (cc, acct), size in PLAN.items():
            entity, cur = ENTITY[cc]
            total = size * growth * (season if acct.startswith("4") or acct == "5200" else 1) * rnd.uniform(0.92, 1.08)
            parts = rnd.choice([1, 2, 3])
            for p in range(parts):   # several postings per month; the last one can be a correction
                amt = round(total / parts, 2)
                posted = me - dt.timedelta(days=rnd.randint(0, 20))
                gl.append([doc, posted.isoformat(), entity, cc, acct, amt, cur])
                doc += 1
            if rnd.random() < 0.08:
                fix = round(-total * rnd.uniform(0.01, 0.05), 2)
                gl.append([doc, me.isoformat(), entity, cc, acct, fix, cur])
                doc += 1

    budget = []
    for i, me in enumerate(fy26):
        season = 1.12 if me.month in (11, 12, 3) else 0.95 if me.month in (7, 8) else 1.0
        for (cc, acct), size in PLAN.items():
            _, cur = ENTITY[cc]
            rate = {"USD": 1.0, "EUR": 1.10, "GBP": 1.30}[cur]   # budget rates, fixed for the year
            amt = size * 1.07 * rate * (season if acct.startswith("4") or acct == "5200" else 1)
            budget.append([me.isoformat(), cc, acct, round(amt, 2)])
    forecast = []
    for me in fy26[6:]:
        season = 1.12 if me.month == 3 else 1.0
        for (cc, acct), size in PLAN.items():
            _, cur = ENTITY[cc]
            rate = {"USD": 1.0, "EUR": 1.09, "GBP": 1.29}[cur]
            amt = size * 1.06 * rate * (season if acct.startswith("4") or acct == "5200" else 1) * rnd.uniform(0.97, 1.03)
            forecast.append(["FC-Q2", me.isoformat(), cc, acct, round(amt, 2)])

    heads, cash = [], []
    level = dict(HEADS)
    bal = {"ALD-US": 2_400_000.0, "ALD-DE": 650_000.0, "ALD-UK": 180_000.0}
    for me in actual_months:
        for cc in HEADS:
            level[cc] = max(1, level[cc] + rnd.choice([0, 0, 0, 1, 1, -1]))
            heads.append([me.isoformat(), cc, level[cc]])
        for ent, cur in (("ALD-US", "USD"), ("ALD-DE", "EUR"), ("ALD-UK", "GBP")):
            bal[ent] = round(bal[ent] * rnd.uniform(0.97, 1.05), 2)
            cash.append([me.isoformat(), ent, cur, bal[ent]])

    write(folder, "org.csv", ["cost_center", "cost_center_name", "parent_cost_center"], [list(o) for o in ORG])
    write(folder, "cost_center_entities.csv", ["cost_center", "entity", "currency"],
          [[cc, e, c] for cc, (e, c) in ENTITY.items()])
    write(folder, "accounts.csv", ["account", "account_name", "account_type"], [list(a) for a in ACCOUNTS])
    write(folder, "fx_rates.csv", ["month_end", "currency", "avg_rate_to_usd", "closing_rate_to_usd"], fx)
    write(folder, "gl_actuals.csv", ["document_no", "posting_date", "entity", "cost_center", "account",
                                     "amount_local", "currency"], gl)
    write(folder, "budget.csv", ["month_end", "cost_center", "account", "amount_usd"], budget)
    write(folder, "forecast.csv", ["version", "month_end", "cost_center", "account", "amount_usd"], forecast)
    write(folder, "headcount.csv", ["month_end", "cost_center", "headcount"], heads)
    write(folder, "cash_balances.csv", ["month_end", "entity", "currency", "closing_balance_local"], cash)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
