"""Kill tests for sql_dialects.py (docs/quality/mutation/batch-794.md).

A Spark call whose name starts with a digit is refused by name, and the refusal is final: sql.parse
doesn't read the query again as DuckDB SQL. DuckDB's reader takes `1.2.3(1)` (and then stops on it
when it runs), so without `final` the refusal was lost.
"""

from __future__ import annotations

import pytest

from fabric_desktop import sql


@pytest.mark.parametrize("query", ["SELECT 1.2.3(1)", "SELECT a FROM t WHERE 1.2.3('d')"])
def test_a_call_named_with_a_leading_digit_is_refused_and_not_read_as_duckdb(query):
    with pytest.raises(ValueError, match="Could not read the query: 3 isn't a function's name: a name can't start "
                                         "with a digit"):
        sql.parse(query, "spark")
