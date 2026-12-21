"""Tests that kill the depgraph.py mutants batch 668 found surviving (docs/quality/mutation/batch-668.md)."""

from __future__ import annotations

import ast

from fabric_desktop import depgraph


def _sum(terms: int) -> str:
    return "y = 1\nx = " + " + ".join(["y"] * terms) + "\n"


def test_the_depth_limit_is_300_levels():
    # A sum of 297 terms is a tree just 300 levels deep, counting the module as level 1, so it is read;
    # one more term is not.
    assert depgraph.MAX_DEPTH == 300
    assert depgraph.analyze(_sum(297))["parsed"] is True
    deep = depgraph.analyze(_sum(298))
    assert deep["parsed"] is False
    assert deep["dynamic"] == [{"line": 1, "text": "is nested more than 300 levels deep, so it isn't read"}]


def test_deeper_than_counts_the_top_node_as_level_one():
    tree = ast.parse("x")  # Module > Expr > Name > Load: 4 levels
    assert depgraph._deeper_than(tree, 4) is False
    assert depgraph._deeper_than(tree, 3) is True


def test_a_sql_cell_reading_the_last_result_uses_it_rather_than_a_table():
    got = depgraph.analyze("%%sql\nSELECT * FROM _sqldf")
    assert got["reads"] == []
    assert got["uses"] == ["_sqldf"]


def test_a_sql_cell_reading_a_table_doesnt_use_the_last_result():
    got = depgraph.analyze("%%sql\nSELECT * FROM sales JOIN _sqldf ON 1 = 1")
    assert got["reads"] == [{"kind": "table", "name": "dbo.sales", "line": 1}]
    assert got["uses"] == ["_sqldf"]
    plain = depgraph.analyze("%%sql\nSELECT * FROM sales")
    assert plain["reads"] == [{"kind": "table", "name": "dbo.sales", "line": 1}]
    assert plain["uses"] == []


def test_only_notebook_run_runs_another_notebook():
    assert depgraph.analyze("job.run()\n")["dynamic"] == []
    assert depgraph.analyze("notebook.exit(1)\n")["dynamic"] == []
    assert depgraph.analyze("notebookutils.notebook.run('other')\n")["dynamic"] == [
        {"line": 1, "text": "runs another notebook"}]


def test_only_spark_a_lakehouse_or_a_reader_reads_a_table():
    assert depgraph.analyze("df = spark.table('sales')\n")["reads"] == [{"kind": "table", "name": "dbo.sales", "line": 1}]
    assert depgraph.analyze("df = layout.table('sales')\n")["reads"] == []


def test_open_for_reading_isnt_a_write_but_for_writing_is():
    assert depgraph.analyze("f = open('a.txt', 'r')\n")["effects"] == []
    assert depgraph.analyze("f = open('a.txt', 'rb')\n")["effects"] == []
    assert depgraph.analyze("f = open('a.txt', 'w')\n")["effects"] == [{"line": 1, "text": "writes the file a.txt"}]
    assert depgraph.analyze("f = open('a.txt', 'a')\n")["effects"] == [{"line": 1, "text": "writes the file a.txt"}]
