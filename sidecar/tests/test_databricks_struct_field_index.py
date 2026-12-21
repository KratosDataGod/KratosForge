"""WR-363: a column index on a struct field read the element before, where Spark and Databricks count from 0.
r.l[n] in transform(sa, r -> r.l[n]) gave 0 for 5, and the same went for the other index paths that sqlglot
can't type: a field of a map's value (ma[n].l[n]), of a filter's or transform's element, two fields deep
(r.s.l[n]), an index inside zip_with's, map_filter's, transform_values', map_zip_with's and array_sort's lambdas
(the person's nodes now go into those rewrites, so their index mark is kept), and a key of the map that
map_filter, transform_values, transform_keys, map_concat and map_zip_with give. concat(a, b)[n] read a || b[n]."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import CellRequest, SessionConfig

TABLE = ("CREATE TABLE q (n INT, st STRUCT<l: ARRAY<INT>, s: STRUCT<l: ARRAY<INT>>>, sa ARRAY<STRUCT<l: ARRAY<INT>>>, "
         "ma MAP<INT, STRUCT<l: ARRAY<INT>>>, a ARRAY<INT>); INSERT INTO q VALUES "
         "(1, named_struct('l', array(0, 5, 6), 's', named_struct('l', array(0, 7))), "
         "array(named_struct('l', array(0, 5, 6))), map(1, named_struct('l', array(0, 8))), array(0, 9))")


@pytest.fixture(scope="module", params=["databricks", "spark"])
def run(request):
    session = local_sql.DuckDBSession(SessionConfig("nb"))

    def run(code):
        result = session.execute(CellRequest(code, "sql", request.param))
        output = result.outputs[-1] if result.outputs else {}
        if result.status != "ok":
            return "error: " + str(output.get("evalue") or output.get("text"))
        return output.get("rows")
    run.dialect = request.param  # type: ignore[attr-defined]
    assert not str(run(TABLE)).startswith("error")
    yield run
    session.close()


@pytest.mark.parametrize("code, want", [
    ("transform(sa, r -> r.l[n])[0]", 5),  # the bug as found
    ("aggregate(sa, 0, (s, r) -> s + r.l[n])", 5),
    ("transform(array(st), r -> r.s.l[n])[0]", 7),  # two fields deep
    ("transform(array(st), r -> r.s)[0].l[n]", 7),
    ("transform(sa, r -> r)[0].l[n]", 5),
    ("filter(sa, r -> r.l[n] = 5)[0].l[n]", 5),
    ("transform(sa, (r, i) -> r.l[i + n])[0]", 5),
    ("ma[n].l[n]", 8),  # a field of a map's value
    ("map_entries(ma)[0].value.l[n]", 8),
    ("map_values(ma)[0].l[n]", 8),
    ("zip_with(a, a, (x, y) -> a[n])[0]", 9),  # an index inside a rewritten lambda
    ("transform_values(ma, (k, v) -> v.l[n])[1]", 8),
    ("transform_values(ma, (k, v) -> v)[1].l[n]", 8),  # a key of the map a rewrite gives
    ("map_filter(ma, (k, v) -> v.l[n] = 8)[1].l[n]", 8),
    ("transform_keys(ma, (k, v) -> k)[1].l[n]", 8),
    ("map_concat(ma, map(2, named_struct('l', array(0, 3))))[1].l[n]", 8),
    ("map_zip_with(ma, ma, (k, x, y) -> a[n])[1]", 9),
    ("map_zip_with(ma, ma, (k, x, y) -> x.l[n])[1]", 8),
    ("array_sort(a, (l, r) -> CASE WHEN a[n] = l THEN -1 WHEN a[n] = r THEN 1 ELSE 0 END)[0]", 9),
    ("concat(a, a)[n]", 9),
    # already right, kept so: a struct column, a literal, element_at's 1-based place
    ("st.s.l[n]", 7), ("sa[n - 1].l[n]", 5), ("named_struct('l', array(0, 4)).l[n]", 4),
    ("transform(a, x -> st.l[n])[0]", 5), ("transform(sa, r -> element_at(r.l, n + 1))[0]", 5),
])
def test_index_reads_from_zero(run, code, want):
    assert run(f"SELECT {code} FROM q") == [[want]]


@pytest.mark.parametrize("code", ["transform(sa, r -> r.l[n + 4])[0]", "transform_values(ma, (k, v) -> v.l[n + 4])[1]",
                                  "transform(sa, r -> r.l[-1])[0]"])
def test_out_of_range(run, code):
    got = run(f"SELECT {code} FROM q")
    if run.dialect == "databricks":  # type: ignore[attr-defined]
        assert str(got).startswith("error: ") and "INVALID_ARRAY_INDEX" in str(got)
    else:  # Spark without ANSI: NULL
        assert got == [[None]]


def test_names_stay_the_persons(run):
    """A lambda argument named like a DuckDB keyword still reads the lambda's value, now its body goes in as a node."""
    assert run("SELECT zip_with(a, a, (left, right) -> left + right)[1] FROM q") == [[18]]
    assert run("SELECT transform_values(ma, (k, left) -> left.l[1])[1] FROM q") == [[8]]
    assert run("SELECT map_zip_with(map(1, 2), map(1, 3), (k, x, y) -> x + y)[1] FROM q") == [[5]]


def _chain(depth: int, wrap: str, start: str) -> str:
    code = start
    for _ in range(depth):
        code = wrap.format(code)
    return code


TOO_DEEP = "nested too deeply"
ZIP_BODY = "size(zip_with(a, a, (x, y) -> x + {}))"
SORT_COMPARATOR = "size(array_sort(a, (l, r) -> {} - 1))"
VALUES_BODY = "size(map_keys(transform_values(ma, (k, v) -> v.l[0] + {})))"


@pytest.mark.parametrize("wrap, most", [(ZIP_BODY, 2), (VALUES_BODY, 3), (SORT_COMPARATOR, 2)])
def test_a_lambda_body_chain_stops_past_its_depth(run, wrap, most):
    """Security review: the person's lambda body now goes into these rewrites as a node, so their nesting is
    counted with aggregate's (sql._deeper) and refused by name past it, where DuckDB's bind of the nested lambdas
    took GBs. zip_with and the comparator hold the body a lambda deeper, so they count one and a half levels and stop
    a level sooner (WR-365): three took 1.2 to 1.8 GB on DuckDB 2.0."""
    assert not str(run(f"SELECT {_chain(most, wrap, '1')} FROM q")).startswith("error")
    assert TOO_DEEP in str(run(f"SELECT {_chain(most + 1, wrap, '1')} FROM q"))


def test_a_mix_of_aggregate_and_zip_with_shares_the_count(run):
    inner = "aggregate(a, 0, (s, z) -> s + {})"
    code = _chain(1, inner, "size(zip_with(a, a, (x, y) -> x + 1))")  # one and a half levels, then one
    assert not str(run(f"SELECT {code} FROM q")).startswith("error")
    assert TOO_DEEP in str(run(f"SELECT {inner.format(code)} FROM q"))


def test_a_mix_of_aggregate_and_the_comparator_shares_the_count(run):
    """Three comparators deep are already refused by the reader, so this mix is what shows the comparator counts one
    and a half levels: one inside an aggregate answers, one inside two aggregates is refused (Fifth on #3864)."""
    inner = "aggregate(a, 0, (s, z) -> s + {})"
    code = inner.format("size(array_sort(a, (l, r) -> l - r))")
    assert not str(run(f"SELECT {code} FROM q")).startswith("error")
    assert TOO_DEEP in str(run(f"SELECT {inner.format(code)} FROM q"))


def test_a_zip_with_chain_through_its_arrays_stays_linear(run):
    """zip_with reads each array once (through kf_z), so a chain through its first argument grows by one copy a
    level, not four, and isn't counted: its arrays sit outside the template's lambdas."""
    code = _chain(10, "zip_with({}, a, (x, y) -> x + y)", "a")
    assert str(run(f"SELECT {code} FROM q")[0][0]) in ("[0, 99]",)  # a = [0, 9], added 10 more times
