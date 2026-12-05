"""Spark's error classes for a failed CAST in Databricks SQL on the DuckDB engine (WR-175).

Databricks SQL runs with ANSI mode on, so a CAST that can't be made stops the query, as it stops here. Spark
names the stop with an error class: CAST_INVALID_INPUT for text that isn't a value of the target type
(``CAST('x' AS DOUBLE)``, ``CAST('2' AS BOOLEAN)``, ``CAST('1' AS DATE)``), CAST_OVERFLOW for a number past
the target's range (``CAST(1e20 AS INT)``). DuckDB stops on the same casts with its own conversion error; this
module gives that error Spark's class and words, in the shape this engine's own ANSI casts already use
(sql.spark_integer_cast). Errors it doesn't recognize keep DuckDB's text.

What the class can't carry: DuckDB's message names the value as DuckDB writes it, so a FLOAT or DECIMAL value
past an integer's range keeps DuckDB's text (Databricks SQL's own casts of those stop with Spark's class first,
sql._ansi_overflow, WR-193), and a TIMESTAMP_NTZ is named "TIMESTAMP". A DOUBLE past FLOAT's range
is Infinity before DuckDB sees it (sql.spark_float_cast, WR-194); DuckDB's error for any other cast to FLOAT or DOUBLE
keeps its text, as Spark's casts to them don't check a range.
"""

from __future__ import annotations

import math
import re

from .databricks_variant import _java_double

# DuckDB's type names in its conversion errors, as Spark names the same types
_TYPES = {"DOUBLE": "DOUBLE", "FLOAT": "FLOAT", "BOOL": "BOOLEAN", "BOOLEAN": "BOOLEAN", "INT8": "TINYINT",
          "INT16": "SMALLINT", "INT32": "INT", "INT64": "BIGINT", "INT128": "DECIMAL(38,0)"}
# Spark's literal suffix for a whole number of each type (Literal.sql): 1Y, 1S, 1, 1L
_SUFFIX = {"INT8": "Y", "INT16": "S", "INT32": "", "INT64": "L"}

_STRING = re.compile(r"Conversion Error: Could not convert string '(.*)' to (\w+)", re.S)
_DATE = re.compile(r'Conversion Error: (?:invalid (date|timestamp) field format: "(.*)", expected format is .*'
                   r'|(date|timestamp) field value out of range: "(.*)")', re.S)
_RANGE = re.compile(r"Conversion Error: Type (\w+) with value (\S+) can't be cast because the value is out of "
                    r"range for the destination type (\w+)", re.S)


def invalid_input(value: str, to: str) -> str:
    return (f"[CAST_INVALID_INPUT] The value '{value[:200]}' of the type \"STRING\" cannot be cast to \"{to}\" "
            "because it is malformed. Use try_cast to tolerate malformed input and return NULL instead.")


def overflow(value: str, source: str, to: str) -> str:
    return (f"[CAST_OVERFLOW] The value {value} of the type \"{source}\" cannot be cast to \"{to}\" due to an "
            "overflow. Use try_cast to tolerate overflow and return NULL instead.")


def spark_cast_error(message: str) -> str | None:
    """Spark's error for DuckDB's conversion error ``message`` (its first line), or None for any other."""
    # DuckDB adds the column a cast read from, which is this engine's own (kf_cast) in a rewritten CAST
    line = re.sub(r" when casting from source column \S+$", "", message.split("\n", 1)[0].strip())
    found = _STRING.fullmatch(line)
    if found and found.group(2) in _TYPES:
        return invalid_input(found.group(1), _TYPES[found.group(2)])
    found = _DATE.fullmatch(line)
    if found:
        kind = found.group(1) or found.group(3)
        return invalid_input(found.group(2) if found.group(2) is not None else found.group(4), kind.upper())
    found = _RANGE.fullmatch(line)
    if found and found.group(3) in _TYPES and found.group(3) not in ("FLOAT", "DOUBLE"):
        # Spark's cast of a DOUBLE to FLOAT doesn't check its range, ANSI on or off: DuckDB's text is kept
        source, value = found.group(1), found.group(2)
        if source == "DOUBLE":
            try:
                number = float(value)
            except ValueError:
                return None
            # Spark names a double as its Literal's SQL: 1.0E20D, CAST('NaN' AS DOUBLE)
            shown = (_java_double(number) + "D" if math.isfinite(number) else
                     "CAST('NaN' AS DOUBLE)" if math.isnan(number) else
                     f"CAST('{'-' if number < 0 else ''}Infinity' AS DOUBLE)")
        elif source in _SUFFIX and re.fullmatch(r"-?\d+", value):
            shown = value + _SUFFIX[source]
        else:
            return None  # a FLOAT or DECIMAL as DuckDB writes it isn't Spark's value: DuckDB's text is kept
        return overflow(shown, _TYPES[source], _TYPES[found.group(3)])
    return None
