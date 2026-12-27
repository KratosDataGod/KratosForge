"""WR-666: ALTER TABLE ... SET or UNSET TBLPROPERTIES from notebook code on this PC is refused by name,
before anything in the call runs, and says where a table's history retention is set instead. It used to
reach DuckDB and fail with a parser error that named an internal view."""

from __future__ import annotations

import pytest
from deltalake import DeltaTable

from test_time_travel import lake, run  # noqa: F401 - the attached lakehouse with dbo.sales

REFUSED = ("isn't run from notebook code on this PC, so nothing was changed. To change how long a table keeps "
           "its history, set Keep history on its layer, then run Optimize on it from Table health, which sets "
           "its retention properties. Change other table properties in Fabric.")


def config(lake):
    return dict(DeltaTable(str(lake / "dbo" / "sales")).metadata().configuration)


@pytest.mark.parametrize("code, said", [
    ("spark.sql(\"ALTER TABLE dbo.sales SET TBLPROPERTIES ('delta.logRetentionDuration' = 'interval 30 days')\")",
     "ALTER TABLE dbo.sales SET TBLPROPERTIES"),
    ("%%sql\nALTER TABLE sales SET TBLPROPERTIES ('delta.deletedFileRetentionDuration' = 'interval 1 days')",
     "ALTER TABLE sales SET TBLPROPERTIES"),
    ("spark.sql(\"alter table `dbo`.`sales` unset tblproperties ('delta.logRetentionDuration')\")",
     "ALTER TABLE `dbo`.`sales` UNSET TBLPROPERTIES"),
    ("spark.sql(\"-- keep more\\n  ALTER  TABLE dbo.sales\\n SET TBLPROPERTIES ('a' = 'b')\")",
     "ALTER TABLE dbo.sales SET TBLPROPERTIES"),
])
def test_a_table_property_change_is_refused_by_name_and_changes_nothing(lake, code, said):
    before = config(lake)
    status, text = run(code)
    assert status == "error"
    assert f"{said} {REFUSED}" in text and "Parser Error" not in text and "__lakehouse_table" not in text
    assert config(lake) == before


def test_nothing_earlier_in_the_call_runs(lake):
    status, text = run("spark.sql(\"CREATE OR REPLACE TEMP VIEW early AS SELECT 1 AS x; "
                       "ALTER TABLE dbo.sales SET TBLPROPERTIES ('a' = 'b')\")")
    assert status == "error" and REFUSED in text
    status, text = run("spark.sql(\"SELECT * FROM early\").show()")
    assert status == "error"  # the view before it wasn't made


@pytest.mark.parametrize("query, said", [  # WR-954: comments anywhere, and IF EXISTS, don't hide it
    ("ALTER /* c */ TABLE dbo.sales SET TBLPROPERTIES ('a' = 'b')", "ALTER TABLE dbo.sales SET"),
    ("ALTER TABLE dbo.sales /* c */ SET TBLPROPERTIES ('a' = 'b')", "ALTER TABLE dbo.sales SET"),
    ("ALTER TABLE IF EXISTS dbo.sales UNSET TBLPROPERTIES ('a')", "ALTER TABLE dbo.sales UNSET"),
    ("SELECT 1; /* c */ ALTER TABLE dbo.sales SET TBLPROPERTIES ('a' = 'b')", "ALTER TABLE dbo.sales SET"),
    ("SELECT 1;\\n-- c\\nALTER TABLE dbo.sales SET TBLPROPERTIES ('a' = 'b')", "ALTER TABLE dbo.sales SET"),
    ("SELECT '/*' AS x; ALTER TABLE dbo.sales SET TBLPROPERTIES ('a' = 'b')", "ALTER TABLE dbo.sales SET"),
    ("SELECT 'it\\\\'s -- x' AS a; ALTER TABLE dbo.sales SET TBLPROPERTIES ('a' = 'b')", "ALTER TABLE dbo.sales SET"),
    ("SELECT 'a\\\\'' AS a, '/*' AS b; ALTER TABLE dbo.sales SET TBLPROPERTIES ('a' = 'b'); SELECT '*/' AS c",
     "ALTER TABLE dbo.sales SET"),
    ("SELECT 'a\\\\'' AS a, '--' AS b; ALTER TABLE dbo.sales SET TBLPROPERTIES ('a' = 'b')", "ALTER TABLE dbo.sales SET"),
    # only the escape handling refuses this one: the comment before ALTER hides it from the query as written (Fourth)
    ("SELECT 'it\\\\'s -- x' AS a; /* c */ ALTER TABLE dbo.sales SET TBLPROPERTIES ('a' = 'b')", "ALTER TABLE dbo.sales SET"),
])
def test_a_comment_or_if_exists_doesnt_hide_a_table_property_change(lake, query, said):
    before = config(lake)
    status, text = run(f"spark.sql(\"{query}\")")
    assert status == "error" and f"{said} TBLPROPERTIES {REFUSED}" in text and "Parser Error" not in text
    assert config(lake) == before


@pytest.mark.parametrize("query", [
    "SELECT 'ALTER TABLE t SET TBLPROPERTIES' AS words",
    "SELECT '-- x' AS a, 'ALTER TABLE t SET TBLPROPERTIES' AS b",
    "SELECT 1 AS tblproperties",
])
def test_the_words_elsewhere_arent_refused(lake, query):
    status, text = run(f"spark.sql(\"{query}\").show()")
    assert status == "ok" and REFUSED not in text
