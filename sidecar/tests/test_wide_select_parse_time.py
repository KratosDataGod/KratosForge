"""WR-642: reading a wide select list takes time in proportion to its width.

Naming each selected expression as Spark does found the statement's tables again for every column, so a
select of 2,000 expressions took quadratic time: 18 s for 2,000 Databricks ``s:k`` paths (15 KB) and 15 s
for 2,000 Spark ``c + 1``, by thread CPU time. The tables are now found once per statement; measured warm
in a Linux container, those read in about 0.7 s and 0.5 s.
"""

from __future__ import annotations

import time

import pytest

from fabric_desktop import sql
from fabric_desktop.engines import local_sql


def wide(n: int, item: str) -> str:
    return "SELECT " + ", ".join(item.format(i=i) for i in range(n)) + " FROM t"


@pytest.mark.parametrize(("read", "item"), [
    (local_sql._databricks, "s:k{i}"),
    (sql.parse, "c{i} + 1"),
])
def test_a_wide_select_reads_in_time_linear_in_its_width(read, item):
    read(wide(10, item))  # imports and caches are not the bound's
    started = time.thread_time()
    statements = read(wide(2000, item))
    took = time.thread_time() - started
    assert len(statements) == 1 and len(statements[0].expressions) == 2000
    # The bound catches a pass per column over the whole statement (over 20 s before), not noise.
    assert took < 6, f"2,000 columns took {took:.1f} s"



def test_a_wide_call_does_not_keep_its_template_read():
    """A template whose size follows the query (to_csv's fields, elt's values) is read each time, so a wide
    call doesn't hold its parsed tree (over 50 MB for these two) for the life of the engine."""
    import gc
    import tracemalloc

    from fabric_desktop import spark_builtins_sql

    sql.parse("SELECT upper(c) FROM t")  # fixed templates, which are kept, are read before measuring
    fields = ", ".join(f"'f{i}', c{i}" for i in range(1000))
    values = ", ".join(f"c{i}" for i in range(2000))
    kept = spark_builtins_sql._kept_template.cache_info().currsize
    gc.collect()
    tracemalloc.start()
    try:
        sql.parse(f"SELECT to_csv(named_struct({fields})), elt(1, {values}) FROM t")
        gc.collect()
        held = tracemalloc.get_traced_memory()[0]
    finally:
        tracemalloc.stop()
    assert held < 4 << 20, f"{held / (1 << 20):.1f} MB still held after the query was read"
    assert spark_builtins_sql._kept_template.cache_info().currsize == kept
