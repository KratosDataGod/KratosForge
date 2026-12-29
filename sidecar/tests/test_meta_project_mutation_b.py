"""Tests that kill the meta/project.py mutants batch 656 found surviving (docs/quality/mutation/batch-656.md)."""

from __future__ import annotations

import pytest

from fabric_desktop.meta import project as P
from fabric_desktop.meta.templates import init_project


def test_delta_choice_goes_right_after_the_name():
    text = 'name = "t"\nkind = "x"\n[a]\nb = 1\n'
    assert P.with_delta_choice(text, "v2", None, []) == 'name = "t"\ndelta_features = "v2"\nkind = "x"\n[a]\nb = 1\n'


def test_without_a_name_the_delta_choice_goes_after_the_last_top_level_key():
    text = 'kind = "x"\nother = 2\n[a]\nb = 1\n'
    assert P.with_delta_choice(text, "v2", None, []) == 'kind = "x"\nother = 2\ndelta_features = "v2"\n[a]\nb = 1\n'


@pytest.fixture
def sample(tmp_path):
    return init_project(tmp_path / "project", "3", "Chris", True)


def test_no_source_rename_has_no_problems(sample):
    got = P.rename_problems(sample, sample.entities["gold.fact_sales"])
    assert got == [] and isinstance(got, list)


def test_a_rename_onto_a_name_the_source_keeps_says_to_rename_that_too(sample):
    e = sample.entities["gold.fact_sales"]
    e.spec["source"]["rename"] = {"modified_at": "order_date"}
    assert P.rename_problems(sample, e) == [(
        "gold.fact_sales: source rename gives two columns the name order_date (modified_at and order_date itself), "
        "and a table can't hold both; rename order_date too, or pick another new name")]


def test_two_renames_onto_one_new_name_say_to_rename_one_of_them(sample):
    e = sample.entities["gold.fact_sales"]
    e.spec["source"]["rename"] = {"modified_at": "day", "order_date": "day"}
    assert P.rename_problems(sample, e) == [(
        "gold.fact_sales: source rename gives two columns the name day (modified_at and order_date), "
        "and a table can't hold both; rename one of them to another name")]


def test_a_watermark_the_source_doesnt_give_is_a_problem(sample):
    e = sample.entities["gold.fact_sales"]
    assert P._watermark_problems(e, {"modified_at"}, False) == []
    assert P._watermark_problems(e, set(), False) == [(
        "gold.fact_sales: load watermark modified_at isn't a column the source gives (gold.fact_sales makes it), "
        "so a run can't pick out the new rows and reads them all again; name a contract column the source gives, "
        "like a modified date")]


def test_a_reader_list_over_several_lines_is_refused_and_nothing_changes():
    text = 'name = "t"\ndelta_readers = [\n"duckdb",\n]\n'
    with pytest.raises(ValueError, match="one line"):
        P.with_delta_choice(text, "v2", ["fabric_spark"], [])


def test_delta_summary_lists_the_chosen_readers_or_the_defaults_when_the_choice_is_wrong(sample):
    e = sample.entities["gold.fact_sales"]
    e.spec["delta_readers"] = ["fabric_spark"]
    assert e.delta_summary()["readers"] == ["fabric_spark"]
    e.spec["delta_readers"] = ["nope"]
    assert e.delta_summary()["readers"] == ["sql_endpoint", "direct_lake"]


def test_prod_typed_asks_only_prod_for_its_name(sample):
    sample.environments["prod"] = {"workspace_name": "Sales Prod"}
    P.prod_typed(sample, "dev", "anything", "the promote", "Nothing was changed.")
    P.prod_typed(sample, "prod", "Sales Prod", "the promote", "Nothing was changed.")
    with pytest.raises(PermissionError, match="Sales Prod is the Prod workspace"):
        P.prod_typed(sample, "prod", "sales prod", "the promote", "Nothing was changed.")


def test_a_file_without_a_last_newline_gets_none_added():
    assert P.with_delta_choice('name = "t"', "v2", None, []) == 'name = "t"\ndelta_features = "v2"'
    assert P.with_delta_choice("", "v2", None, []) == 'delta_features = "v2"\n'


def test_a_watermark_that_isnt_a_contract_column_is_named_when_nothing_renames_it(sample):
    e = sample.entities["gold.fact_sales"]
    e.spec["load"]["watermark"] = "nope"
    want = ("gold.fact_sales: load watermark nope isn't a contract column, so no run saves it and every run "
            "reads all the rows again; name a contract column the source gives, like a modified date")
    assert want in P.validate(sample)


def test_with_no_top_level_keys_the_delta_choice_goes_first():
    text = "# notes\n[a]\nb = 1\n"
    assert P.with_delta_choice(text, "v2", None, []) == 'delta_features = "v2"\n# notes\n[a]\nb = 1\n'


def test_delta_policies_cover_each_entity_on_a_known_layer(sample):
    assert sorted(sample.delta_policies()) == [
        ("LH_Bronze", "dbo", "customers"), ("LH_Bronze", "dbo", "orders"), ("LH_Gold", "dbo", "dim_customer"),
        ("LH_Gold", "dbo", "fact_sales"), ("LH_Silver", "dbo", "customers"), ("LH_Silver", "dbo", "orders")]


def test_closing_brackets_end_the_nesting_they_close():
    # 20 groups side by side are one bracket deep, well inside the limit of 32.
    assert P.sql_expr(" + ".join(["(a)"] * 20)) is not None


def test_code_reads_keeps_only_names(sample):
    e = sample.entities["gold.fact_sales"]
    e.spec["hooks"] = {"reads": ["silver.orders", "", 5, ["x"]]}
    assert e.code_reads() == ["silver.orders"]


def test_a_reader_choice_is_written_as_a_list():
    text = 'name = "t"\n[a]\nb = 1\n'
    assert P.with_delta_choice(text, "v2", ["fabric_spark"], []) == (
        'name = "t"\ndelta_features = "v2"\ndelta_readers = ["fabric_spark"]\n[a]\nb = 1\n')


def test_a_rename_from_a_source_the_project_doesnt_have_has_no_rename_problems(sample):
    # The unknown source and the list are refused on their own; the rename check gives an empty list.
    e = sample.entities["gold.fact_sales"]
    for entity in ("silver.nope", ["silver.orders"]):
        e.spec["source"] = {"entity": entity, "rename": {"a": "b"}}
        got = P.rename_problems(sample, e)
        assert got == [] and isinstance(got, list)
