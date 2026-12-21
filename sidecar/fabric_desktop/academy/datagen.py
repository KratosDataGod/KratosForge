"""Academy enterprise datasets (ACP-06): synthetic business data for ten industries, at four scales, with the
problems real data has, planted on purpose and listed in a manifest.

Learn's ``shop`` dataset (learn/datasets.py) stays the small teaching set. This one is for realistic work:
history, several source systems, time zones, currencies and the mess between them.

``generate(con, industry, scale, seed)`` makes one DuckDB schema named after the industry, in the connection
the caller gives (a lab's own database), with four tables:

    fx_rates      currency, rate_date, to_usd
    parties       party_sk, party_key, source_system, name, region, email, tax_id,
                  valid_from, valid_to, is_current                      (a slowly changing dimension)
    items         item_code, name, category, unit_price
    transactions  txn_id, party_key, item_code, source_system, event_utc, event_local, quantity,
                  amount, currency, channel, loaded_at

What a party, an item and a transaction are depends on the industry (``INDUSTRIES``: in retail a customer, a
product and a sale; in healthcare a patient, a procedure and an encounter). The manifest names them.

Planted problems (``PROBLEMS``), each at rows chosen by row number so the counts are exact on every DuckDB
version, and each counted from the data into the manifest:

    missing_values        regions and amounts left empty
    duplicates            transactions loaded twice with the same txn_id
    invalid_keys          party keys that break the key format
    orphans               transactions for parties that don't exist
    late_arriving         transactions loaded weeks after they happened
    scd_history           parties whose region changed, kept as dated versions
    schema_drift          the channel column, added part way through the year (empty before)
    time_zones            local times in several offsets, and some with no offset at all
    currencies            amounts in four currencies, with daily rates to USD
    inconsistent_sources  the same party in two systems with different key and name formats
    sensitive_fields      synthetic emails and tax ids, marked synthetic, never real

Every value is made here from the seed. Names, emails and ids are obviously synthetic (``example.com``,
``SYN-``). Nothing is downloaded, nothing is read from or written to a file, and no network is used.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

import duckdb

from ..duckdb_rows import one_row

SCALES = {"S": 1_000, "M": 100_000, "L": 2_000_000}   # transactions; parties and items scale with them
MAX_CUSTOM = 20_000_000
TABLES = ("fx_rates", "parties", "items", "transactions")
REGIONS = (("North America", "USD", "-05:00"), ("United Kingdom", "GBP", "+00:00"),
           ("Europe", "EUR", "+01:00"), ("Japan", "JPY", "+09:00"))
DRIFT_DAY = 120                         # the channel column starts being filled this many days into the year
PROBLEMS = ("missing_values", "duplicates", "invalid_keys", "orphans", "late_arriving", "scd_history",
            "schema_drift", "time_zones", "currencies", "inconsistent_sources", "sensitive_fields")

INDUSTRIES: dict[str, dict[str, Any]] = {
    "manufacturing": {"party": "customer", "item": "part", "txn": "shipment",
                      "categories": ("Bearings", "Motors", "Valves", "Sensors", "Housings"), "price": (5, 900),
                      "channels": ("EDI", "Portal", "Sales rep")},
    "retail": {"party": "customer", "item": "product", "txn": "sale",
               "categories": ("Apparel", "Home", "Electronics", "Grocery", "Toys"), "price": (2, 400),
               "channels": ("Store", "Web", "App")},
    "healthcare": {"party": "patient", "item": "procedure", "txn": "encounter",
                   "categories": ("Consultation", "Imaging", "Laboratory", "Surgery", "Therapy"), "price": (40, 6000),
                   "channels": ("Inpatient", "Outpatient", "Telehealth")},
    "financial_services": {"party": "account holder", "item": "product", "txn": "transaction",
                           "categories": ("Checking", "Savings", "Card", "Loan", "Brokerage"), "price": (1, 5000),
                           "channels": ("Branch", "Online", "Mobile")},
    "insurance": {"party": "policyholder", "item": "policy type", "txn": "claim",
                  "categories": ("Auto", "Home", "Life", "Travel", "Pet"), "price": (50, 20000),
                  "channels": ("Agent", "Online", "Phone")},
    "hospitality": {"party": "guest", "item": "room type", "txn": "stay",
                    "categories": ("Standard", "Deluxe", "Suite", "Family", "Accessible"), "price": (60, 900),
                    "channels": ("Direct", "Agency", "Walk-in")},
    "logistics": {"party": "shipper", "item": "service", "txn": "consignment",
                  "categories": ("Parcel", "Pallet", "Freight", "Express", "Cold chain"), "price": (8, 3000),
                  "channels": ("API", "Portal", "Phone")},
    "professional_services": {"party": "client", "item": "service line", "txn": "timesheet entry",
                              "categories": ("Audit", "Advisory", "Tax", "Legal", "Engineering"), "price": (90, 450),
                              "channels": ("On site", "Remote", "Hybrid")},
    "government": {"party": "citizen", "item": "service", "txn": "application",
                   "categories": ("Permits", "Licences", "Benefits", "Registrations", "Inspections"), "price": (0, 500),
                   "channels": ("Office", "Online", "Post")},
    "education": {"party": "student", "item": "course", "txn": "enrolment",
                  "categories": ("Mathematics", "Science", "Languages", "Arts", "Computing"), "price": (50, 3000),
                  "channels": ("Campus", "Online", "Blended")},
}


def _h(expr: str, seed: int, salt: int) -> str:
    return f"CAST(hash({expr}, {int(seed)}, {int(salt)}) % 1000000007 AS BIGINT)"


def _sql_list(values: tuple[str, ...]) -> str:
    return "[" + ", ".join("'" + v.replace("'", "''") + "'" for v in values) + "]"


def _rows(scale: str | int) -> int:
    if isinstance(scale, bool):
        raise ValueError("scale is S, M, L or a number of transactions")
    if isinstance(scale, int):
        if not 100 <= scale <= MAX_CUSTOM:
            raise ValueError(f"A custom scale is 100 to {MAX_CUSTOM:,} transactions")
        return scale
    if scale not in SCALES:
        raise ValueError(f"scale is one of {', '.join(SCALES)} or a number of transactions")
    return SCALES[scale]


def generate(con: duckdb.DuckDBPyConnection, industry: str, scale: str | int = "S", seed: int = 7) -> dict[str, Any]:
    """Make ``<industry>.fx_rates``, ``.parties``, ``.items`` and ``.transactions`` in ``con`` (replacing them) and
    return the manifest: {industry, scale, seed, labels, tables: {name: rows}, problems: [{kind, table, rows,
    how_to_find}]}."""
    if industry not in INDUSTRIES:
        raise ValueError(f"industry is one of {', '.join(INDUSTRIES)}")
    if not re.fullmatch(r"[a-z_]+", industry):          # it names a schema; INDUSTRIES keys are all like this
        raise ValueError("industry names a schema")
    n = _rows(scale)
    seed = int(seed)
    cfg = INDUSTRIES[industry]
    n_party = max(50, n // 20)
    n_item = max(20, n // 200)
    lo, hi = cfg["price"]
    regions = _sql_list(tuple(r[0] for r in REGIONS))
    currencies = _sql_list(tuple(r[1] for r in REGIONS))
    offsets = _sql_list(tuple(r[2] for r in REGIONS))
    s = industry
    con.execute(f"CREATE SCHEMA IF NOT EXISTS {s}")
    con.execute(f"""
        CREATE OR REPLACE TABLE {s}.fx_rates AS
        SELECT c.currency, DATE '2025-01-01' + CAST(d.i AS INTEGER) AS rate_date,
               CAST(CASE c.currency WHEN 'USD' THEN 1 WHEN 'GBP' THEN 1.25 WHEN 'EUR' THEN 1.08 ELSE 0.0067 END
                    * (1 + ({_h('d.i', seed, 40)} % 401 - 200) / 10000.0) AS DECIMAL(12,6)) AS to_usd
        FROM (SELECT unnest({currencies}) AS currency) c, range(0, 365) d(i)
        ORDER BY 1, 2""")
    # parties: one ERP row per party; every 5th has an older version with another region (SCD type 2);
    # every 11th is also in the CRM with a lower-case key and an untidy name.
    con.execute(f"""
        CREATE OR REPLACE TABLE {s}.parties AS
        WITH base AS (
            SELECT i, 'P-' || lpad(i::VARCHAR, 6, '0') AS party_key,
                   1 + {_h('i', seed, 1)} % 4 AS r_now, 1 + ({_h('i', seed, 1)} + 1) % 4 AS r_old,
                   DATE '2023-01-01' + CAST({_h('i', seed, 2)} % 600 AS INTEGER) AS since
            FROM range(1, {n_party + 1}) t(i)),
        versions AS (
            SELECT i, party_key, 'erp' AS source_system, r_now AS r, since AS valid_from, NULL::DATE AS valid_to,
                   TRUE AS is_current, 0 AS v FROM base
            UNION ALL
            SELECT i, party_key, 'erp', r_old, since - 400, since, FALSE, 1 FROM base WHERE i % 5 = 0
            UNION ALL
            SELECT i, lower(party_key), 'crm', r_now, since, NULL, TRUE, 2 FROM base WHERE i % 11 = 0)
        SELECT row_number() OVER (ORDER BY i, v) AS party_sk, party_key, source_system,
               CASE WHEN v = 2 THEN '  ' || upper('Synthetic {cfg['party']} ' || i) || ' '
                    ELSE 'Synthetic {cfg['party']} ' || i END AS name,
               CASE WHEN i % 37 = 0 AND v = 0 THEN NULL ELSE {regions}[r] END AS region,
               '{cfg['party'].replace(' ', '.')}' || i || '@example.com' AS email,
               'SYN-' || lpad((i % 1000)::VARCHAR, 3, '0') || '-' || lpad((i % 97)::VARCHAR, 2, '0') || '-'
                   || lpad((i % 9973)::VARCHAR, 4, '0') AS tax_id,
               valid_from, valid_to, is_current
        FROM versions ORDER BY party_sk""")
    con.execute(f"""
        CREATE OR REPLACE TABLE {s}.items AS
        SELECT 'I-' || lpad(i::VARCHAR, 5, '0') AS item_code, '{cfg['item'].capitalize()} ' || i AS name,
               {_sql_list(cfg['categories'])}[1 + i % {len(cfg['categories'])}] AS category,
               CAST({lo} + {_h('i', seed, 3)} % ({(hi - lo) * 100 + 1}) / 100.0 AS DECIMAL(12,2)) AS unit_price
        FROM range(1, {n_item + 1}) t(i) ORDER BY i""")
    con.execute(f"""
        CREATE OR REPLACE TABLE {s}.transactions AS
        WITH t AS (
            SELECT i, 1 + {_h('i', seed, 10)} % {n_party} AS p, 1 + {_h('i', seed, 11)} % {n_item} AS it,
                   TIMESTAMP '2025-01-01' + INTERVAL (CAST({_h('i', seed, 12)} % 525600 AS INTEGER)) MINUTE AS event_utc,
                   CAST(1 + {_h('i', seed, 13)} % 9 AS INTEGER) AS quantity
            FROM range(1, {n + 1}) r(i)),
        x AS (
            SELECT t.*, 1 + {_h('t.p', seed, 1)} % 4 AS r, items.unit_price FROM t
            JOIN {s}.items ON items.item_code = 'I-' || lpad(t.it::VARCHAR, 5, '0'))
        SELECT 'T-' || lpad(i::VARCHAR, 8, '0') AS txn_id,
               CASE WHEN i % 151 = 0 THEN lower('P-' || p::VARCHAR) || ' '
                    WHEN i % 173 = 0 THEN 'P-9' || lpad(i::VARCHAR, 8, '0')
                    ELSE 'P-' || lpad(p::VARCHAR, 6, '0') END AS party_key,
               'I-' || lpad(it::VARCHAR, 5, '0') AS item_code,
               CASE WHEN i % 3 = 0 THEN 'pos' ELSE 'erp' END AS source_system,
               event_utc,
               CASE WHEN i % 7 = 0 THEN strftime(event_utc + to_hours(CAST(replace(split_part({offsets}[r], ':', 1), '+', '') AS INTEGER)), '%Y-%m-%d %H:%M:%S')
                    ELSE strftime(event_utc + to_hours(CAST(replace(split_part({offsets}[r], ':', 1), '+', '') AS INTEGER)), '%Y-%m-%d %H:%M:%S') || {offsets}[r]
               END AS event_local,
               quantity,
               CASE WHEN i % 211 = 0 THEN NULL
                    ELSE CAST(unit_price * quantity / (CASE {currencies}[r] WHEN 'USD' THEN 1 WHEN 'GBP' THEN 1.25
                                                          WHEN 'EUR' THEN 1.08 ELSE 0.0067 END) AS DECIMAL(14,2)) END AS amount,
               {currencies}[r] AS currency,
               CASE WHEN event_utc < TIMESTAMP '2025-01-01' + INTERVAL {DRIFT_DAY} DAY THEN NULL
                    ELSE {_sql_list(cfg['channels'])}[1 + i % {len(cfg['channels'])}] END AS channel,
               event_utc + CASE WHEN i % 89 = 0 THEN INTERVAL 20 DAY ELSE INTERVAL 1 HOUR END AS loaded_at
        FROM x ORDER BY i""")
    con.execute(f"INSERT INTO {s}.transactions SELECT * FROM {s}.transactions "
                f"WHERE CAST(substr(txn_id, 3) AS BIGINT) % 97 = 0")
    return manifest(con, industry, scale, seed)


def _count(con: duckdb.DuckDBPyConnection, sql: str) -> int:
    return int(one_row(con.execute(sql))[0])


def manifest(con: duckdb.DuckDBPyConnection, industry: str, scale: str | int, seed: int) -> dict[str, Any]:
    """What ``generate()`` made, with every planted problem counted from the data itself."""
    if industry not in INDUSTRIES:
        raise ValueError(f"industry is one of {', '.join(INDUSTRIES)}")
    s, cfg = industry, INDUSTRIES[industry]
    key = r"'^P-[0-9]{6}$'"
    found = {
        "missing_values": ("parties, transactions",
                           _count(con, f"SELECT count(*) FROM {s}.parties WHERE region IS NULL")
                           + _count(con, f"SELECT count(*) FROM {s}.transactions WHERE amount IS NULL"),
                           "Count NULL region in parties and NULL amount in transactions"),
        "duplicates": ("transactions", _count(con, f"SELECT count(*) - count(DISTINCT txn_id) FROM {s}.transactions"),
                       "txn_id is meant to be unique: group by it and look for more than one row"),
        "invalid_keys": ("transactions",
                         _count(con, f"SELECT count(*) FROM {s}.transactions WHERE NOT regexp_full_match(party_key, {key}) "
                                     "AND NOT regexp_full_match(party_key, '^P-9[0-9]{8}$')"),
                         "A party key is P- and six digits; compare with a regular expression"),
        "orphans": ("transactions",
                    _count(con, f"SELECT count(*) FROM {s}.transactions t WHERE regexp_full_match(t.party_key, '^P-9[0-9]{{8}}$') "
                                f"AND NOT EXISTS (SELECT 1 FROM {s}.parties p WHERE p.party_key = t.party_key)"),
                    "Well-formed keys with no matching party: an anti-join on party_key"),
        "late_arriving": ("transactions",
                          _count(con, f"SELECT count(*) FROM {s}.transactions WHERE loaded_at - event_utc > INTERVAL 7 DAY"),
                          "Compare loaded_at with event_utc; these arrive weeks late"),
        "scd_history": ("parties", _count(con, f"SELECT count(*) FROM {s}.parties WHERE NOT is_current"),
                        "Older versions of a party: is_current false, with valid_from and valid_to"),
        "schema_drift": ("transactions", _count(con, f"SELECT count(*) FROM {s}.transactions WHERE channel IS NULL"),
                         f"channel was added {DRIFT_DAY} days into the year; earlier rows have none"),
        "time_zones": ("transactions",
                       _count(con, f"SELECT count(*) FROM {s}.transactions WHERE NOT regexp_matches(event_local, '[+-][0-9]{{2}}:[0-9]{{2}}$')"),
                       "event_local is local time; these rows have no offset, so only event_utc is safe to compare"),
        "currencies": ("transactions, fx_rates", _count(con, f"SELECT count(DISTINCT currency) FROM {s}.transactions"),
                       "Amounts are in each region's currency; convert with fx_rates on the event's day"),
        "inconsistent_sources": ("parties", _count(con, f"SELECT count(*) FROM {s}.parties WHERE source_system = 'crm'"),
                                 "The CRM holds some parties again with lower-case keys and untidy names; match on upper(trim(key))"),
        "sensitive_fields": ("parties", _count(con, f"SELECT count(*) FROM {s}.parties"),
                             "email and tax_id look personal but are synthetic (example.com, SYN-); treat them as sensitive anyway"),
    }
    return {"industry": industry, "scale": scale, "seed": int(seed),
            "labels": {"party": cfg["party"], "item": cfg["item"], "transaction": cfg["txn"]},
            "tables": {t: _count(con, f"SELECT count(*) FROM {s}.{t}") for t in TABLES},
            "problems": [{"kind": k, "table": v[0], "rows": v[1], "how_to_find": v[2]} for k, v in found.items()]}


def fingerprint(con: duckdb.DuckDBPyConnection, industry: str) -> str:
    """One SHA-256 over the industry's four tables in full row order: equal fingerprints, equal data."""
    if industry not in INDUSTRIES:
        raise ValueError(f"industry is one of {', '.join(INDUSTRIES)}")
    digest = hashlib.sha256()
    for t in TABLES:
        rows = con.execute(f"SELECT * FROM {industry}.{t} ORDER BY ALL").fetchall()  # noqa: S608 - fixed names
        digest.update(f"{t}:{len(rows)}:".encode())
        for r in rows:
            digest.update(repr(r).encode())
    return digest.hexdigest()
