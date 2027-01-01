"""WR-1051 lines (#4077) no test reached: a Python bool in a literal slot is Spark's true or false, in the call and
in the column's name, as PySpark's lit gives it (Spark 3.5.3 and 4.0.1: map_contains_key(map(true, 1), true))."""
import pytest


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture
def ns():
    from fabric_desktop.notebook import Kernel
    namespace = Kernel().namespace
    exec("from pyspark.sql import functions as F", namespace)  # noqa: S102 - a fixed import
    return namespace


@pytest.mark.parametrize("value, word, found", [(True, "true", True), (False, "false", False)])
def test_a_bool_in_a_literal_slot_is_sparks_boolean(ns, value, word, found):
    out = eval(f"spark.range(1).select(F.map_contains_key(F.expr('map(true, 1)'), {value!r}))", ns)  # noqa: S307
    name = f"map_contains_key(map(true, 1), {word})"
    assert out.columns == [name]
    assert [r[name] for r in out.collect()] == [found]
