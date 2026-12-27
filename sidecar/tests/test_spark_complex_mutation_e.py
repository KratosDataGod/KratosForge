"""spark_complex.py's sequence (WR-375) and the read-once tree helper behind nested array_contains, array_position,
size and sequence (WR-374, WR-380), at their edges (docs/quality/mutation/batch-826.md)."""

from __future__ import annotations

from sqlglot import exp

from fabric_desktop import spark_complex as sc


def _series() -> tuple[exp.Expr, exp.Expr]:
    node = exp.GenerateSeries(start=exp.column("s"), end=exp.column("e"))
    holder = exp.Tuple(expressions=[node])
    return holder, node


def _sequenced(start: str, end: str) -> exp.Expr:
    holder, node = _series()
    sc._sequence(node, exp.DataType.build(start), exp.DataType.build(end))
    return holder.expressions[0]


def test_sequence_of_a_whole_number_and_another_type_is_left_as_duckdbs():
    # only two whole numbers or two dates/timestamps are Spark's sequence; anything else is left to DuckDB
    for start, end in (("INT", "DOUBLE"), ("DOUBLE", "INT"), ("DATE", "INT"), ("INT", "DATE"), ("TEXT", "DATE")):
        assert isinstance(_sequenced(start, end), exp.GenerateSeries), (start, end)


def _cast_targets(tree: exp.Expr) -> set[str]:
    # sqlglot versions read DuckDB's TIMESTAMP as TIMESTAMP or TIMESTAMPNTZ: both are a timestamp without a zone
    T = exp.DataType.Type
    named = {T.TIMESTAMPNTZ: "TIMESTAMP", T.TIMESTAMP: "TIMESTAMP", T.TIMESTAMPTZ: "TIMESTAMPTZ", T.DATE: "DATE"}
    return {named.get(c.to.this, c.to.this.value) for c in tree.find_all(exp.Cast)}


def test_sequence_of_dates_and_timestamps_counts_in_its_own_kind_of_time():
    # dates and timestamps without a zone are counted as TIMESTAMP; with a zone as TIMESTAMPTZ
    dates = _sequenced("DATE", "DATE")
    assert "TIMESTAMPTZ" not in _cast_targets(dates)
    assert {"TIMESTAMP", "DATE"} <= _cast_targets(dates)
    plain = _sequenced("TIMESTAMP", "TIMESTAMP")
    assert "TIMESTAMPTZ" not in _cast_targets(plain)
    assert "TIMESTAMP" in _cast_targets(plain)
    zoned = _sequenced("TIMESTAMPTZ", "TIMESTAMP")
    assert "TIMESTAMPTZ" in _cast_targets(zoned)
    assert "TIMESTAMP" not in _cast_targets(zoned)


def test_placed_puts_the_part_itself_in_its_first_place_and_copies_in_the_others():
    part = exp.column("x")
    tree = sc._placed("{a} + {a}", a=part)
    assert tree.this is part
    assert tree.expression is not part
    assert tree.expression.name == "x"
    single = exp.column("y")
    assert sc._placed("{a} + 1", a=single).this is single
