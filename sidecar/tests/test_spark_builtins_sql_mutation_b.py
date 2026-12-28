"""Kill tests for spark_builtins_sql.py (docs/quality/mutation/batch-848.md).

_with_args reads an argument past _BIND_ABOVE once, in a lambda. For a generator's UNNEST (WR-393) the binding
goes inside the UNNEST's argument, and only when every place the argument is read is inside it; a place
outside it (here a max_depth named argument) keeps the argument written out where it is read. A template
that isn't an UNNEST is bound as a whole.
"""

from __future__ import annotations

from sqlglot import exp

from fabric_desktop import spark_builtins_sql


def _big() -> exp.Expression:
    return spark_builtins_sql.sqlglot.parse_one(f"[{' + '.join(f'm{i}' for i in range(50))}]", read="duckdb")


def test_inside_is_true_only_for_the_node_itself_and_what_sits_under_it():
    tree = spark_builtins_sql.sqlglot.parse_one("x + (y * z)")
    product = tree.find(exp.Mul)
    assert spark_builtins_sql._inside(product, product)
    assert spark_builtins_sql._inside(product.this, product)
    assert not spark_builtins_sql._inside(tree.this, product)
    assert not spark_builtins_sql._inside(tree, product)


def test_an_unnest_reading_its_argument_outside_its_value_is_not_bound():
    template = "UNNEST(CASE WHEN fj_arg0 IS NULL THEN [NULL] ELSE fj_arg0 END, max_depth := LEN(fj_arg0))"
    tree = spark_builtins_sql._with_args(template, [_big()])
    assert isinstance(tree, exp.Explode)
    assert tree.find(exp.Lambda) is None
    assert not [c.name for c in tree.find_all(exp.Column) if c.name.startswith("kf_bound")]
    assert tree.sql("duckdb").count("m49") == 3


def test_a_template_that_is_no_unnest_is_bound_as_a_whole():
    tree = spark_builtins_sql._with_args("fj_arg0 + fj_arg0", [_big()])
    assert isinstance(tree, exp.Bracket)  # (LIST_TRANSFORM([value], kf_bound0 -> kf_bound0 + kf_bound0))[1]
    lam = tree.find(exp.Lambda)
    assert lam is not None and isinstance(lam.this, exp.Add)
    assert tree.sql("duckdb").count("m49") == 1
