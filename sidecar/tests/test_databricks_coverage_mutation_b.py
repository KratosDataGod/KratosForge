"""databricks_coverage.py paths its re-score (batch 732, docs/quality/mutation/batch-732.md) found untested:
the listed checks added since batch 383 for functions that now run as in Databricks (WR-330: AES, zstd and
the vector aggregates) give Databricks' documented answer here. A wrong listed value would show these
functions as Differs on the coverage page."""

from __future__ import annotations

import pytest

from fabric_desktop import databricks_coverage as dc


@pytest.fixture(scope="module")
def con():
    return dc.connect()


@pytest.mark.parametrize("name", ["aes_encrypt", "try_zstd_decompress", "vector_avg", "vector_sum", "zstd_compress",
                                  "zstd_decompress"])
def test_the_wr330_listed_checks_give_databricks_answer_here(con, name):
    listed = dc.DATABRICKS_CHECKS[name]
    assert dc._listed(listed, con) == ("runs", listed.get("note", ""))
