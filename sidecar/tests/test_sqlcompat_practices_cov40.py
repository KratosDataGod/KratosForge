"""SQL practices (sqlcompat/practices.py): the edge cases of the leading-wildcard LIKE rule and the
ROW_NUMBER-as-a-key rule that the other tests don't reach.

- A LIKE '%...' outside any clause (in an IF) isn't a WHERE filter, so SQ016 stays quiet.
- ROW_NUMBER() in a VALUES list isn't a select item, so DM002 can't tell what it numbers.
- ROW_NUMBER() in a CTE before INSERT ... SELECT is judged by its own alias, not the INSERT's list.
- ROW_NUMBER() in a derived table under the INSERT's SELECT isn't matched to the INSERT's list
  either: the list's position can't be told through FROM, so its own alias decides."""

from __future__ import annotations

from fabric_desktop.sqlcompat import practices as p


def rules(sql: str) -> list[str]:
    return [f["rule_id"] for f in p.check(sql)["findings"]]


def test_a_leading_wildcard_like_in_a_where_is_reported():
    assert "SQ016" in rules("SELECT a FROM dbo.t WHERE b LIKE '%x'")


def test_a_leading_wildcard_like_outside_any_clause_isnt_a_filter():
    assert "SQ016" not in rules("IF @name LIKE '%x' PRINT 1")


def test_row_number_in_a_values_list_isnt_read_as_numbering_a_key():
    assert "DM002" not in rules("INSERT INTO dbo.t VALUES (ROW_NUMBER() OVER (ORDER BY x))")


def test_row_number_in_a_cte_before_the_insert_is_judged_by_its_own_alias():
    keyed = "WITH c AS (SELECT ROW_NUMBER() OVER (ORDER BY x) AS id_key FROM dbo.s) INSERT INTO dbo.t (id) SELECT id_key FROM c"
    plain = "WITH c AS (SELECT ROW_NUMBER() OVER (ORDER BY x) AS n FROM dbo.s) INSERT INTO dbo.t (id_key) SELECT n FROM c"
    assert "DM002" in rules(keyed)
    assert "DM002" not in rules(plain)


def test_row_number_in_a_derived_table_is_judged_by_its_own_alias_not_the_insert_list():
    plain = "INSERT INTO dbo.t (a_key) SELECT n FROM (SELECT ROW_NUMBER() OVER (ORDER BY y) AS n FROM dbo.s) AS q"
    keyed = "INSERT INTO dbo.t (a) SELECT n_key FROM (SELECT ROW_NUMBER() OVER (ORDER BY y) AS n_key FROM dbo.s) AS q"
    assert "DM002" not in rules(plain)
    assert "DM002" in rules(keyed)
