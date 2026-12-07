"""Find columns that look like personal, health or payment data (PB-060 part A).

The scan suggests; a person accepts. It reads a sample of a table on this PC and keeps only, per
column, how many values matched which pattern. No value is kept, returned, logged or put in an
error message: a failure names the column and the kind of error, never its text, because a
conversion error can quote the value it failed on.

Rules, so a large or hostile table can't stall the scan:
- every value is cut to MAX_CHARS before it is matched;
- every pattern is a flat, anchored regular expression with no nested repetition, run by Polars
  (Rust's regex engine, linear in the input);
- the checks after a match (Luhn for cards, mod-97 for IBANs, the SSN number rules, IPv4 ranges)
  are plain loops over a value of at most MAX_CHARS.

The sample is a Polars frame held only for the call: it is never written to the cache, a temp file
or the catalog.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Iterable

import polars as pl

DEFAULT_ROWS = 10_000
MAX_ROWS = 100_000
MAX_CHARS = 256
THRESHOLD = 0.8  # share of non-empty sampled values that must match before the values suggest anything
MARKERS = ("pii", "phi", "pci")
LEVELS = ("", "public", "internal", "confidential", "restricted")  # mesh.CLASSIFICATIONS, weakest first


def level(classification: str) -> int:
    c = str(classification or "").lower()
    return LEVELS.index(c) if c in LEVELS else 0


def stricter(a: str, b: str) -> str:
    """The stricter of two classifications ("" is none)."""
    return a if level(a) >= level(b) else b


# ---------------------------------------------------------------------------- checks after a match

def _digits(value: str) -> str:
    return "".join(ch for ch in value if ch.isdigit())


def luhn(value: str) -> bool:
    d = _digits(value)
    if not 13 <= len(d) <= 19:
        return False
    total = 0
    for i, ch in enumerate(reversed(d)):
        n = int(ch)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def iban(value: str) -> bool:
    v = value.replace(" ", "").upper()
    if not 15 <= len(v) <= 34:
        return False
    moved = v[4:] + v[:4]
    rest = 0
    for ch in moved:
        if ch.isdigit():
            rest = (rest * 10 + int(ch)) % 97
        elif "A" <= ch <= "Z":
            rest = (rest * 100 + ord(ch) - 55) % 97
        else:
            return False
    return rest == 1


def us_ssn(value: str) -> bool:
    area, group, serial = value[:3], value[4:6], value[7:]
    return area not in ("000", "666") and not area.startswith("9") and group != "00" and serial != "0000"


def ipv4(value: str) -> bool:
    return all(int(part) <= 255 for part in value.split("."))


def phone(value: str) -> bool:
    return 10 <= len(_digits(value)) <= 15


@dataclass(frozen=True)
class Pattern:
    id: str
    label: str
    marker: str
    classification: str
    regex: str  # anchored, no nested repetition
    check: Callable[[str], bool] | None = None


# Most specific first: a value two patterns match counts for the earlier one.
PATTERNS: tuple[Pattern, ...] = (
    Pattern("email", "Email address", "pii", "confidential", r"^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,190}\.[A-Za-z]{2,24}$"),
    Pattern("us_ssn", "US SSN (checked)", "pii", "restricted", r"^[0-9]{3}-[0-9]{2}-[0-9]{4}$", us_ssn),
    Pattern("card", "Card number (Luhn)", "pci", "restricted", r"^[0-9][0-9 \-]{11,22}[0-9]$", luhn),
    Pattern("iban", "IBAN (checked)", "pci", "restricted", r"^[A-Z]{2}[0-9]{2}[A-Z0-9 ]{11,40}$", iban),
    Pattern("ipv4", "IP address", "pii", "confidential", r"^[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}$", ipv4),
    # a phone has a separator or a leading +, so a column of plain numbers (ids) isn't one
    Pattern("phone", "Phone number", "pii", "confidential", r"^\+?[0-9]{0,4}[ ().\-+][0-9 ().\-]{6,20}$", phone),
)

# Column names that say what they hold, matched on the name's words (lower case, split on _ - space and
# camelCase). (words, label, marker, classification); the first that matches wins.
NAME_RULES: tuple[tuple[tuple[str, ...], str, str, str], ...] = (
    (("ssn",), "SSN in the name", "pii", "restricted"),
    (("social", "security"), "SSN in the name", "pii", "restricted"),
    (("tax", "id"), "Tax id in the name", "pii", "restricted"),
    (("national", "id"), "National id in the name", "pii", "restricted"),
    (("passport",), "Passport in the name", "pii", "restricted"),
    (("card", "number"), "Card number in the name", "pci", "restricted"),
    (("credit", "card"), "Card number in the name", "pci", "restricted"),
    (("iban",), "IBAN in the name", "pci", "restricted"),
    (("diagnosis",), "Health data in the name", "phi", "restricted"),
    (("icd",), "Health data in the name", "phi", "restricted"),
    (("mrn",), "Health data in the name", "phi", "restricted"),
    (("patient",), "Health data in the name", "phi", "restricted"),
    (("medical",), "Health data in the name", "phi", "restricted"),
    (("email",), "Email in the name", "pii", "confidential"),
    (("phone",), "Phone in the name", "pii", "confidential"),
    (("mobile",), "Phone in the name", "pii", "confidential"),
    (("dob",), "Date of birth in the name", "pii", "confidential"),
    (("birth",), "Date of birth in the name", "pii", "confidential"),
    (("birthdate",), "Date of birth in the name", "pii", "confidential"),
    (("first", "name"), "Person's name in the name", "pii", "confidential"),
    (("last", "name"), "Person's name in the name", "pii", "confidential"),
    (("full", "name"), "Person's name in the name", "pii", "confidential"),
    (("surname",), "Person's name in the name", "pii", "confidential"),
    (("street",), "Address in the name", "pii", "confidential"),
    (("address",), "Address in the name", "pii", "confidential"),
    (("postcode",), "Address in the name", "pii", "confidential"),
    (("ip",), "IP address in the name", "pii", "confidential"),
)


def name_words(column: str) -> list[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", column[:MAX_CHARS])
    return [w for w in re.split(r"[^A-Za-z0-9]+", spaced.lower()) if w]


def by_name(column: str) -> tuple[str, str, str] | None:
    words = name_words(column)
    if "address" in words and "ip" in words:
        return "IP address in the name", "pii", "confidential"
    if "address" in words and "email" in words:
        return "Email in the name", "pii", "confidential"
    for need, label, marker, cls in NAME_RULES:
        if all(w in words for w in need):
            return label, marker, cls
    return None


# ---------------------------------------------------------------------------- the scan

_SKIP = (pl.List, pl.Array, pl.Struct, pl.Binary, pl.Object, pl.Null)


def _matched(values: pl.Series, p: Pattern) -> int:
    hits = values.filter(values.str.contains(p.regex))
    if p.check is None or hits.is_empty():
        return hits.len()
    return sum(1 for v in hits.to_list() if p.check(v))


def scan_column(frame: pl.DataFrame, column: str) -> dict[str, Any]:
    """What one column looks like: {sampled, found: {pattern, label, marker, classification, matched,
    ratio, by} | None}. ``by`` is "values" or "name". Raises ScanError with no value in it."""
    named = by_name(column)
    try:
        dtype = frame.schema[column]
        if isinstance(dtype, _SKIP):
            values = pl.Series([], dtype=pl.String)
        else:
            s = frame.get_column(column)
            if s.dtype != pl.String:
                s = s.cast(pl.String, strict=False)
            s = s.drop_nulls().str.strip_chars().str.slice(0, MAX_CHARS)
            values = s.filter(s != "")
        sampled = values.len()
        best: tuple[int, Pattern] | None = None
        if sampled:
            for p in PATTERNS:
                n = _matched(values, p)
                if n and (best is None or n > best[0]):
                    best = (n, p)
    except Exception as exc:  # noqa: BLE001 - its text can quote a value, so only its kind is kept
        raise ScanError(column, type(exc).__name__) from None
    if best and best[0] / sampled >= THRESHOLD:
        n, p = best
        found = {"pattern": p.id, "label": p.label, "marker": p.marker, "classification": p.classification,
                 "matched": n, "ratio": round(n / sampled, 3), "by": "values"}
    elif named:
        label, marker, cls = named
        found = {"pattern": "name", "label": label, "marker": marker, "classification": cls,
                 "matched": 0, "ratio": 0.0, "by": "name"}
    else:
        found = None
    return {"column": column, "sampled": sampled, "found": found}


class ScanError(Exception):
    """A column couldn't be scanned. Its message names the column and the kind of error only."""

    def __init__(self, column: str, kind: str):
        super().__init__(f"Couldn't scan column {column} ({kind}).")
        self.column = column
        self.kind = kind


def scan(frame: pl.DataFrame, columns: Iterable[str]) -> list[dict[str, Any]]:
    """Each named column that the frame has, scanned; a column that fails says so in ``problem``."""
    out = []
    for c in columns:
        if c not in frame.columns:
            continue
        try:
            out.append(scan_column(frame, c))
        except ScanError as err:
            out.append({"column": c, "sampled": 0, "found": None, "problem": str(err)})
    return out


def sample_rows(rows: Any) -> int:
    try:
        n = int(rows)
    except (TypeError, ValueError):
        raise ValueError(f"rows must be a whole number from 1 to {MAX_ROWS:,}") from None
    if not 1 <= n <= MAX_ROWS:
        raise ValueError(f"rows must be a whole number from 1 to {MAX_ROWS:,}")
    return n
