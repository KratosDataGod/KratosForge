"""C1 data: makes the retail source extracts in exercises/C1/ from a fixed seed. Grading material, not run by
the learner or the checks: run it by hand (python make_data.py <exercise folder>) only to rebuild the CSVs, then
rerun the reference solution and update the expected numbers in exercise.json.

Larkspur Home & Garden is a made-up retailer. Problems planted on purpose, each on rows chosen here so the
counts are exact: resent sales lines (exact copies), lines with no quantity or no price, store codes typed in
lower case or with spaces, walk-in sales with no customer, sales for a customer or product code the master data
doesn't have, and customers sent twice with a newer loyalty tier.
"""

from __future__ import annotations

import csv
import datetime as dt
import random
import sys
from pathlib import Path

SEED = 6001
START, SALES_END = dt.date(2025, 1, 1), dt.date(2026, 6, 30)

STORES = [("ST01", "Larkspur Harbourside", "Portwick", "North"), ("ST02", "Larkspur Fellgate", "Fellgate", "North"),
          ("ST03", "Larkspur Southmere", "Southmere", "South"), ("ST04", "Larkspur Kestrel Park", "Ashby Vale", "South"),
          ("ST05", "Larkspur Eastbrook", "Eastbrook", "East"), ("ST06", "Larkspur Millford", "Millford", "East"),
          ("ST07", "Larkspur Westerly", "Westerly", "West"), ("ST08", "Larkspur Copper Hill", "Copper Hill", "West")]
CATEGORIES = {"Garden": ["Rose pruner", "Hose reel", "Seed tray set", "Compost bin", "Trowel", "Watering can"],
              "Kitchen": ["Cast iron pan", "Knife block", "Herb planter", "Salad spinner", "Spice rack", "Tea towel set"],
              "Lighting": ["Solar path light", "Lantern", "String lights", "Desk lamp", "Floor lamp", "Bulb pack"],
              "Outdoor living": ["Bistro table", "Folding chair", "Parasol", "Fire pit", "Cushion set", "Hammock"]}
PROMOS = [("SPRING25", "Spring garden 2025", dt.date(2025, 3, 15), dt.date(2025, 4, 15), 10),
          ("SUMMER25", "Summer living 2025", dt.date(2025, 6, 20), dt.date(2025, 7, 20), 15),
          ("BFRI25", "Black Friday 2025", dt.date(2025, 11, 24), dt.date(2025, 12, 1), 25),
          ("SPRING26", "Spring garden 2026", dt.date(2026, 3, 14), dt.date(2026, 4, 14), 10)]
FIRST = ["Asha", "Bram", "Cleo", "Dara", "Emil", "Faye", "Gus", "Hana", "Ivo", "Jun", "Kira", "Lev", "Mina", "Noor",
         "Otto", "Pia", "Quin", "Rhea", "Sami", "Tova"]
LAST = ["Alder", "Birch", "Cedar", "Dunmore", "Elmsley", "Fenwick", "Grove", "Heath", "Ivers", "Juniper", "Kale",
        "Linden"]


def month_ends() -> list[dt.date]:
    out, d = [], START
    while d <= SALES_END:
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
    products, n = [], 101
    for cat, names in CATEGORIES.items():
        for name in names:
            products.append((f"P-{n}", name, cat, round(rnd.uniform(4, 180), 2)))
            n += 1
    customers = []
    for i in range(60):
        cid = f"C{1001 + i}"
        customers.append([cid, f"{FIRST[i % 20]} {LAST[(i * 7) % 12]}", rnd.choice(["Bronze", "Bronze", "Silver", "Gold"]),
                          "2024-12-01 09:00:00"])
    resent = [[c[0], c[1], {"Bronze": "Silver", "Silver": "Gold", "Gold": "Gold"}[c[2]], "2025-09-01 09:00:00"]
              for c in (customers[4], customers[17], customers[33])]
    customer_rows = customers + resent

    sales, line = [], 500001
    d = START
    while d <= SALES_END:
        if not (d.month == 12 and d.day in (25, 26)) and not (d.month == 1 and d.day == 1):   # closed days
            busy = 5 if d.month in (4, 5, 6, 7, 11, 12) else 3
            for _ in range(rnd.randint(busy - 1, busy + 1)):
                store = rnd.choice(STORES)[0]
                code, _, cat, price = rnd.choice(products)
                qty = rnd.choice([1, 1, 1, 2, 2, 3, 4])
                if rnd.random() < 0.03:
                    qty = -rnd.choice([1, 1, 2])   # a return
                cust = rnd.choice(customers)[0] if rnd.random() > 0.15 else None   # walk-in: no customer
                promo = next((p for p in PROMOS if p[2] <= d <= p[3]), None) if qty > 0 else None
                disc = round(qty * price * promo[4] / 100, 2) if promo else 0.0
                sales.append([line, d.isoformat(), store, code, cust, qty, price, promo[0] if promo else None, disc])
                line += 1
        d += dt.timedelta(days=1)

    idx = list(range(len(sales)))
    rnd.shuffle(idx)
    no_qty, no_price, messy, orphan_c, orphan_p, dup = idx[:4], idx[4:10], idx[10:50], idx[50:55], idx[55:62], idx[62:92]
    for i in no_qty:
        sales[i][5] = None
    for i in no_price:
        sales[i][6] = None
    for k, i in enumerate(messy):
        sales[i][2] = [sales[i][2].lower(), sales[i][2].title(), f"{sales[i][2]} ", f" {sales[i][2].lower()}"][k % 4]
    for i in orphan_c:
        sales[i][4] = "C1099"
    for i in orphan_p:
        sales[i][3] = "P-199"
    for i in dup:   # clean lines resent: exact copies, appended later in the file
        sales[i][4] = sales[i][4] or customers[0][0]
    rows = sales + [list(sales[i]) for i in dup]
    rows.sort(key=lambda r: (r[1], rnd.random()))

    inv = []
    for me in month_ends():
        for s in STORES:
            for p in products:
                inv.append([me.isoformat(), s[0], p[0], rnd.randint(0, 60)])

    write(folder, "stores.csv", ["store_code", "store_name", "city", "region"], [list(s) for s in STORES])
    write(folder, "products.csv", ["product_code", "product_name", "category", "list_price"], [list(p) for p in products])
    write(folder, "customers.csv", ["customer_id", "customer_name", "loyalty_tier", "updated_at"], customer_rows)
    write(folder, "promotions.csv", ["promo_code", "promo_name", "start_date", "end_date", "discount_pct"],
          [[p[0], p[1], p[2].isoformat(), p[3].isoformat(), p[4]] for p in PROMOS])
    write(folder, "sales_lines.csv", ["line_id", "sale_date", "store_code", "product_code", "customer_id", "quantity",
                                      "unit_price", "promo_code", "discount_amount"], rows)
    write(folder, "inventory_snapshots.csv", ["snapshot_date", "store_code", "product_code", "units_on_hand"], inv)
    write(folder, "users.csv", ["user_upn", "rls_role"],
          [["ava@larkspur.example", "Regional"], ["ben@larkspur.example", "Regional"],
           ["cara@larkspur.example", "Regional"], ["eli@larkspur.example", "Head office"],
           ["finn@larkspur.example", "Regional"], ["gwen@larkspur.example", None],
           ["hal@larkspur.example", "Regional"], ["hal@larkspur.example", "Head office"]])
    write(folder, "region_access.csv", ["user_upn", "region"],
          [["ava@larkspur.example", "North"], ["ben@larkspur.example", "South"],
           ["cara@larkspur.example", "East"], ["cara@larkspur.example", "West"],
           ["hal@larkspur.example", "North"]])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
