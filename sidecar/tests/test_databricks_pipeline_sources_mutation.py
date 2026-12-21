"""Kill tests for engines/databricks_pipeline_sources.py (mutation testing batch 635).

Each test pins an order, a default flow, a refusal to guess or a default the module's other tests left open."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from fabric_desktop.engines import databricks_pipeline_sources as ps

PY_TABLE = 'from pyspark import pipelines as dp\n@dp.table()\ndef t():\n    return spark.read.table("y")\n'


def read(tmp_path: Path, files: dict[str, str]) -> ps.Sources:
    shown = []
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
        shown.append((tmp_path / name, name))
    return ps.read(shown, 10**6)


def test_the_found_things_are_frozen():
    for thing in (ps.Defined("a", ps.VIEW, "f", 1), ps.Flow("a", "b", "f", 1), ps.Read("a", False, "f", 1),
                  ps.Problem(ps.ERROR, "f", 1, "m")):
        with pytest.raises(dataclasses.FrozenInstanceError):
            thing.file = "g"  # type: ignore[misc]


def test_a_python_files_datasets_are_put_in_line_order_after_the_files_before_it(tmp_path):
    found = read(tmp_path, {"a.sql": "\n\n\n\nCREATE MATERIALIZED VIEW mv AS SELECT * FROM x;", "b.py": PY_TABLE})
    assert [(d.name, d.line) for d in found.datasets] == [("mv", 5), ("t", 2)]


def test_a_python_files_flows_are_put_in_line_order_after_the_files_before_it(tmp_path):
    found = read(tmp_path, {"a.sql": "\n\n\n\nCREATE FLOW f AS INSERT INTO t BY NAME SELECT * FROM STREAM(x);",
                            "b.py": PY_TABLE})
    assert [(f.name, f.line) for f in found.flows] == [("f", 5), ("t", 2)]


def test_only_a_streaming_table_with_a_query_has_its_own_flow_in_sql(tmp_path):
    found = read(tmp_path, {"c.sql": "CREATE STREAMING TABLE st;\nCREATE MATERIALIZED VIEW mv AS SELECT 1;\n"
                                     "CREATE STREAMING TABLE q AS SELECT * FROM STREAM(st);"})
    assert [d.name for d in found.datasets] == ["st", "mv", "q"]
    assert [(f.name, f.default) for f in found.flows] == [("q", True)]


def test_only_a_python_streaming_table_has_its_own_flow(tmp_path):
    found = read(tmp_path, {"d.py": "from pyspark import pipelines as dp\n@dp.materialized_view()\ndef m():\n"
                                    "    pass\n@dp.table()\ndef s():\n    pass\n"})
    assert [(d.name, d.kind) for d in found.datasets] == [("m", ps.MATERIALIZED_VIEW), ("s", ps.STREAMING_TABLE)]
    assert [(f.name, f.default) for f in found.flows] == [("s", True)]


def test_other_modules_calls_and_names_that_arent_text_are_passed_over(tmp_path):
    found = read(tmp_path, {"e.py": "import dlt\n@foo.table()\ndef a():\n    pass\nprint(1)\nx = dlt.read(some_var)\n"
                                    "y = dlt.read(5)\nz = foo.read('t')\n"})
    assert found == ps.Sources()


def test_a_flow_into_a_table_no_file_defines_is_reported_by_default():
    found = ps.Sources(flows=[ps.Flow("f", "nowhere", "x.sql", 1)])
    assert [p.severity for p in ps.check(found)] == [ps.WARNING]
    assert ps.check(found, complete=False) == []


# ---------------------------------------------------------------- comments and strings blanked

@pytest.mark.parametrize("text, blanked", [
    ("a -- b\nc", "a     \nc"),
    ("a -- b", "a     "),
    ("x /* b\nc */ y", "x     \n     y"),
    ("/*/ x */y", "        y"),
    ("/**/y", "    y"),
    ("/* never\nx", "        \n "),
    ("'ab' x", "'  ' x"),
    ("'a\\'b' x", "'    ' x"),
    ("'a\\'' x", "'   ' x"),
    ("'ab", "' '"),
    ("'", "'"),
    ("''", "''"),
    ('"x" y', '" " y'),
    ("'a\nb' c", "' \n ' c"),
])
def test_comments_and_the_insides_of_strings_become_spaces_of_the_same_length(text, blanked):
    assert ps._blank_comments_and_strings(text) == blanked


def test_a_block_comment_ends_at_the_first_close_after_its_open(tmp_path):
    found = read(tmp_path, {"a.sql": "/*/ CREATE STREAMING TABLE hidden; */ CREATE MATERIALIZED VIEW mv AS SELECT 1;\n"
                                     "/**/ CREATE MATERIALIZED VIEW shown AS SELECT 1; /* x */"})
    assert [d.name for d in found.datasets] == ["mv", "shown"]


# ---------------------------------------------------------------- line numbers in SQL

def test_a_later_statements_own_flow_and_reads_have_its_line(tmp_path):
    found = read(tmp_path, {"a.sql": "CREATE MATERIALIZED VIEW m AS SELECT 1;\n\n"
                                     "CREATE STREAMING TABLE s AS SELECT * FROM STREAM(src) JOIN other;"})
    assert [(f.name, f.line) for f in found.flows] == [("s", 3)]
    assert [(r.name, r.stream, r.line) for r in found.reads] == [("src", True, 3), ("other", False, 3)]


# ---------------------------------------------------------------- Python

def test_python_that_cant_be_parsed_is_a_warning_at_its_line_or_line_1(tmp_path):
    found = read(tmp_path, {"a.py": "x = 1\ny = 2\nz = (\n", "b.py": "\x00"})
    assert [(p.file, p.line) for p in found.problems] == [("a.py", 3), ("b.py", 1)]
    assert found.problems[1].message == "b.py couldn't be parsed as Python, so its datasets aren't checked (SyntaxError)."


def test_a_named_python_streaming_table_and_its_own_flow_take_that_name(tmp_path):
    found = read(tmp_path, {"a.py": "from pyspark import pipelines as dp\n@dp.table(name='orders')\ndef f():\n    pass\n"})
    assert [d.name for d in found.datasets] == ["orders"]
    assert [(f.name, f.target) for f in found.flows] == [("orders", "orders")]


def test_an_append_flow_decorator_without_a_call_is_passed_over(tmp_path):
    found = read(tmp_path, {"a.py": "from pyspark import pipelines as dp\n@dp.append_flow\ndef f():\n    pass\n"})
    assert found == ps.Sources()


def test_only_sparks_own_table_reads_count(tmp_path):
    found = read(tmp_path, {"a.py": "spark.table('a')\nother.table('b')\nfoo.bar.table('c')\n"
                                    "spark.read.table(name)\nspark.readStream.table('d')\nspark.read.table('e')\n"})
    assert [(r.name, r.stream) for r in found.reads] == [("a", False), ("d", True), ("e", False)]


# ---------------------------------------------------------------- files that aren't read

def test_a_file_over_the_limit_is_a_warning_at_line_1(tmp_path):
    (tmp_path / "a.sql").write_text("CREATE MATERIALIZED VIEW m AS SELECT 1;", encoding="utf-8")
    found = ps.read([(tmp_path / "a.sql", "a.sql")], 5)
    assert found.problems == [ps.Problem(ps.WARNING, "a.sql", 1, "a.sql is over 5 bytes, so its datasets aren't checked.")]


def test_a_file_that_cant_be_read_is_a_warning_at_line_1_with_the_systems_reason(tmp_path):
    (tmp_path / "a.sql").mkdir()
    try:
        (tmp_path / "a.sql").read_text(encoding="utf-8-sig")
    except OSError as exc:
        reason = exc.strerror
    found = ps.read([(tmp_path / "a.sql", "a.sql")], 10**6)
    assert found.problems == [ps.Problem(ps.WARNING, "a.sql", 1, f"a.sql couldn't be read ({reason}).")]
