"""WR-642: reading a wide select list takes time in proportion to its width.

Naming each selected expression as Spark does found the statement's tables again for every column, so a
select of 2,000 expressions took quadratic time: 18 s for 2,000 Databricks ``s:k`` paths (15 KB) and 15 s
for 2,000 Spark ``c + 1``, by thread CPU time. The tables are now found once per statement.

The test compares 2,000 columns with 500 in the same run, so it holds on any machine (WR-654): a fixed
6 s bound failed at 6.5 s on a loaded Windows runner, where Linux takes about 0.85 s. Four times the width
took 3.3 to 5.5 times as long after the fix, and 14 to 15.5 times before it. The sizes are read in turn
(WR-655): a compat job once read 500 at the usual 0.21 s and 2,000 at 1.75 s in all three of its reads,
8.5 times, while the same code reads 3.3 to 5.0 times on both DuckDB 1.5.6 and 2.0.1 here.

The garbage collector is off while timing (WR-945). Thread CPU time counts its collections, and late in a
compat job's worker the heap holds tens of thousands of tests' objects: each full collection walks all of
it, and the 2,000-column read makes enough new objects to set off more of them. Compat jobs read 8.0 and
8.8 times that way. Here, with 20 million other objects on the heap, 2,000 columns took 1.04 to 1.13 s
(6.9 to 7.9 times 500's) with the collector on, and 0.60 to 0.62 s (3.9 to 4.2 times) with it off.

The reads run in a fresh Python process (WR-961). With the collector off, a compat job still read 500 at
the usual 0.20 s and 2,000 at 1.99 s in all three rounds, 10.1 times, on a pull request whose code reads
4.0 to 4.2 times here. A big heap, tracemalloc, a profile hook and a busy memory bus each left the ratio
near 4 here, which points to something the tests before it left in that worker. A fresh process
times this code alone.
"""

from __future__ import annotations

import gc
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from fabric_desktop import sql
from fabric_desktop.engines import local_sql


def wide(n: int, item: str) -> str:
    return "SELECT " + ", ".join(item.format(i=i) for i in range(n)) + " FROM t"


def took(read, narrow: str, broad: str, rounds: int = 3) -> tuple[float, float]:
    """The least thread CPU time of each text over a few rounds. The two are read in turn, so load on the
    runner reaches both sizes alike (WR-655), and a burst in one read doesn't count. The collector is off
    meanwhile, so the time is the reading's own and not the walk of everything else on the heap (WR-945)."""
    best = [float("inf"), float("inf")]
    was_on = gc.isenabled()
    gc.collect()
    gc.disable()
    try:
        for _ in range(rounds):
            for i, text in enumerate((narrow, broad)):
                started = time.thread_time()
                statements = read(text)
                best[i] = min(best[i], time.thread_time() - started)
                assert len(statements) == 1
    finally:
        if was_on:
            gc.enable()
    return best[0], best[1]


READERS = {
    "databricks": (local_sql._databricks, "s:k{i}"),
    "spark": (sql.parse, "c{i} + 1"),
}


def measure(reader: str) -> tuple[float, float]:
    """500 and 2,000 columns timed by ``took``, in this process. The test runs it in a fresh one."""
    read, item = READERS[reader]
    read(wide(10, item))  # imports and caches are not the bound's
    assert len(read(wide(2000, item))[0].expressions) == 2000
    return took(read, wide(500, item), wide(2000, item))


def in_fresh_process(reader: str) -> tuple[float, float]:
    code = ("import json, sys; sys.path.insert(0, sys.argv[1]); "
            "from tests.test_wide_select_parse_time import measure; print(json.dumps(measure(sys.argv[2])))")
    done = subprocess.run([sys.executable, "-c", code, str(Path(__file__).resolve().parents[1]), reader],
                          capture_output=True, text=True, timeout=240, check=False)
    assert done.returncode == 0, done.stderr[-2000:]
    narrow, broad = json.loads(done.stdout.splitlines()[-1])
    return narrow, broad


@pytest.mark.parametrize("reader", READERS)
def test_a_wide_select_reads_in_time_linear_in_its_width(reader):
    narrow, broad = in_fresh_process(reader)
    # Linear is 4 times as long; a pass per column over the whole statement is 16.
    assert broad < 8 * narrow, f"2,000 columns took {broad:.2f} s, {broad / narrow:.1f} times 500's {narrow:.2f} s"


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
