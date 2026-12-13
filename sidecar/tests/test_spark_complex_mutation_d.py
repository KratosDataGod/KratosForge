"""spark_complex.py's tree helpers for the map forms of size (WR-370, WR-372), at their edges
(docs/quality/mutation/batch-824.md)."""

from __future__ import annotations

from sqlglot import exp

from fabric_desktop import spark_complex as sc


def test_placed_reads_its_parts_in_place_unless_told_to_read_them_once():
    # no volatile part and no read_once: the template's own tree, the part put in its place
    tree = sc._placed("{a} + 1", a=exp.column("x"))
    assert isinstance(tree, exp.Add)
    assert tree.this.name == "x"
    assert not list(tree.find_all(exp.Transform))
    # read_once: read through a one-element list, the part found in its struct
    once = sc._placed("{a} + 1", read_once=True, a=exp.column("x"))
    assert isinstance(once, exp.Bracket)
    assert sc._once_arg(once).name == "x"


def test_size_tree_is_minus_one_for_null_with_ansi_off():
    # spark.sql.legacy.sizeOfNull: -1 for a NULL array or map when ANSI is off (the default), NULL with it on
    def empty(tree: exp.Expr) -> exp.Expr:
        return tree.find(exp.If).args["true"]

    assert empty(sc._size_tree(exp.column("x"), False)).sql() == "-1"
    assert empty(sc._size_tree(exp.column("x"), True)).sql() == "-1"
    assert isinstance(empty(sc._size_tree(exp.column("x"), True, ansi=True)), exp.Null)
    assert isinstance(empty(sc._size_tree(exp.column("x"), None)), exp.Null)
