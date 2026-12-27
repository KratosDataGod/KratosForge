"""databricks_pipeline_updates.py paths its first mutation run (batch 720, docs/quality/mutation/batch-720.md)
left untested: the limits at their edges, the words of each refusal, a refusal raised before anything is
read, and what recent_updates says of each update. A fake of the Pipelines API stands in for Databricks."""

from __future__ import annotations

import pytest

from fabric_desktop.engines import databricks_job_authoring as ja
from fabric_desktop.engines import databricks_pipeline_updates as pu

from test_databricks_discovery import HOST, Resp
from test_databricks_pipeline_updates import PID, UPDATES, FakePipelines, _ok, _updates


@pytest.fixture(autouse=True)
def _forget_refused():
    from fabric_desktop.engines import databricks_auth as dba
    dba._REFUSED.clear()
    yield
    dba._REFUSED.clear()


def test_no_options_have_no_problems():
    assert pu.problems(None) == []


def test_the_options_error_says_how_many_problems_only_when_there_are_more_than_one():
    one = pu.PipelineOptionsError(["first."])
    assert str(one) == "first. Fix the options and try again. Nothing was sent."
    two = pu.PipelineOptionsError(["first.", "second."])
    assert str(two) == "first. There are 2 problems in all. Fix the options and try again. Nothing was sent."
    assert two.problems == ["first.", "second."]


def test_a_selection_of_exactly_100_tables_is_sent_and_101_is_not():
    assert pu.problems({"refresh_selection": [f"t{i}" for i in range(100)]}) == []
    assert any("names 101 tables" in p for p in pu.problems({"refresh_selection": [f"t{i}" for i in range(101)]}))


def test_a_table_name_of_255_characters_is_sent_and_256_is_not():
    assert pu.problems({"refresh_selection": ["a" * 255]}) == []
    assert pu.problems({"refresh_selection": ["a" * 256]}) == [
        "refresh_selection[0] is a table name of 1 to 255 printable characters."]


def test_names_in_refusals_are_cut_to_100_characters():
    long = "b" * 150
    twice = pu.problems({"refresh_selection": [long, long.upper()]})
    assert twice == [f"refresh_selection names {'B' * 100!r} twice. Name each table once."]
    unknown = pu.problems({long: 1})
    assert unknown[0].startswith(f"The options have {'b' * 100!r}, which")
    both = pu.problems({"refresh_selection": [long], "full_refresh_selection": [long]})
    assert both == [f"{'b' * 100!r} is in both refresh_selection and full_refresh_selection. Put it in one."]


def test_validate_only_is_refused_with_a_full_refresh_but_not_with_full_refresh_false():
    assert any("materializes nothing" in p for p in pu.problems({"validate_only": True, "full_refresh": True}))
    assert pu.problems({"validate_only": True, "full_refresh": False}) == []


def test_bad_options_are_refused_before_the_pipeline_is_read():
    ws = FakePipelines()
    with pytest.raises(pu.PipelineOptionsError) as e:
        _updates(ws).start(PID, _ok(), {"surprise": True})
    assert e.value.problems and ws.calls == []


def test_an_active_update_names_the_pipeline_by_name():
    ws = FakePipelines(state="RUNNING")
    with pytest.raises(ja.JobsError) as e:
        _updates(ws).start(PID, _ok())
    assert str(e.value).startswith("Pipeline 'sales_lakeflow' already has an update running.")


def test_the_typed_name_refusal_shows_the_name_to_type():
    ws = FakePipelines()
    with pytest.raises(ja.JobsError) as e:
        _updates(ws).start(PID, _ok(), {"full_refresh": True}, "wrong")
    assert str(e.value) == ("This update resets tables, so type the pipeline's name exactly as Databricks shows it "
                            "(sales_lakeflow). Nothing was sent.")
    with pytest.raises(ja.JobsError) as e:
        _updates(FakePipelines(name="")).start(PID, _ok(), {"full_refresh": True}, "")
    assert "()" not in str(e.value) and "shows it. Nothing was sent." in str(e.value)


def test_an_answer_without_an_update_id_keeps_its_200_status():
    ws = FakePipelines([Resp(200, {"nothing": 1})])
    with pytest.raises(ja.JobsError) as e:
        _updates(ws).start(PID, _ok())
    assert e.value.status == 200 and e.value.maybe_done is True


def test_for_tokens_makes_a_pipeline_updates_on_that_host():
    from fabric_desktop.engines import databricks_auth as dba
    tokens = dba.TokenProvider(HOST, lambda: ("x", None), "test")
    made = pu.PipelineUpdates.for_tokens(tokens, FakePipelines())
    assert isinstance(made, pu.PipelineUpdates) and made.host == HOST


def test_recent_updates_say_which_were_validations_and_which_full_refreshes():
    class Fake(FakePipelines):
        def request(self, method, url, headers=None, timeout=None, json=None, params=None):
            if method == "GET" and url[len(HOST):] == UPDATES:
                return Resp(body={"updates": [
                    {"update_id": "u-1", "state": "COMPLETED", "validate_only": True, "full_refresh": False},
                    {"update_id": "u-2", "state": "FAILED", "creation_time": "soon"}]})
            return super().request(method, url, headers, timeout, json, params)

    rows = _updates(Fake()).recent_updates(PID)
    assert rows == [{"update_id": "u-1", "state": "COMPLETED", "created": None, "full_refresh": False, "validate_only": True},
                    {"update_id": "u-2", "state": "FAILED", "created": None, "full_refresh": False, "validate_only": False}]
