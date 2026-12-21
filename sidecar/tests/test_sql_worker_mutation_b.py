"""SQL page's run process (sql_worker.py), mutation batch 695 (docs/quality/mutation/batch-695.md): a re-score
after Compare data came in. A statement before a script's last one gets its own parameter values too, in a
script that isn't split into parts."""

from __future__ import annotations

import pyarrow.ipc as ipc

from fabric_desktop import sql_worker
from tests.test_sql_worker_inprocess import fresh, job, said  # noqa: F401  (fresh is an autouse fixture)


def test_a_statement_before_the_last_gets_its_values_too(tmp_path, capsys):
    run = job(tmp_path, "CREATE TEMP TABLE t AS SELECT 1 + :n AS v; SELECT v + 1 AS w FROM t",
              allow=("read_only", "local_mutation"), params=[{"name": "n", "type": "number", "value": "40"}])
    sql_worker.run(run)
    events = said(capsys)
    assert events[-1]["event"] == "done" and events[-1]["rows"] == 1, events
    assert ipc.open_file(run["out"]).read_all().to_pylist() == [{"w": 42}]
