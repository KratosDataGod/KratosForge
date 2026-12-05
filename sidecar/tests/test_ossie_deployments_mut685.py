"""Mutation batch 685: the Import from Ossie deployment record. The trim settings it hands the run log,
the message cut and what a message withholds, the fidelity counts, the profile fallback, and the reader's
limit. Each test writes only to its own tmp folder."""

from __future__ import annotations

import json

import pytest

from fabric_desktop import model_ossie_deployments as deploys
from fabric_desktop import ossie_profiles


def test_a_line_goes_to_the_run_log_with_a_2_mib_trim_and_2000_rows(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(deploys.runlog, "append", lambda path, row, trim, keep: seen.append((path, row["phase"], trim, keep)))
    rid = deploys.started(tmp_path, env="test", workspace="W", name="M", mode="update", doc={}, who="me",
                          counts={}, fidelity=None, needs_dax=0)
    deploys.finished(tmp_path, rid, "ok")
    assert seen == [(tmp_path / "model_deployments.jsonl", "started", 2 * 1024 * 1024, 2000),
                    (tmp_path / "model_deployments.jsonl", "finished", 2 * 1024 * 1024, 2000)]


def test_a_message_of_200_characters_is_kept_whole_and_201_is_cut():
    assert deploys.message(ValueError("m" * 200)) == "m" * 200
    assert deploys.message(ValueError("m" * 201)) == "m" * 200 + "... (201 characters)"


def test_a_six_character_expression_is_withheld():
    doc = {"model": {"tables": [{"measures": [{"name": "m", "expression": "SUM(x)"}]}]}}
    text = deploys.message(ValueError("SUM(x) was refused"), doc)
    assert "SUM(x)" not in text and text.startswith("<withheld: ")


def test_an_expression_kept_as_a_list_of_lines_is_withheld_whole():
    # Each line is too short to withhold on its own; the expression as one text is not.
    doc = {"model": {"tables": [{"measures": [{"name": "m", "expression": ["SUM(", "x)"]}]}]}}
    text = deploys.message(ValueError("SUM(\nx) was refused"), doc)
    assert "SUM(" not in text and text.endswith(" was refused")


def test_names_and_numbers_beside_an_expression_are_read_past():
    doc = {"model": {"name": "Sales model", "culture": "en-US", "compatibilityLevel": 1604,
                     "tables": [{"name": "Orders", "measures": [{"name": "Total", "expression": "SUM(Orders[x])"}]}]}}
    text = deploys.message(ValueError("SUM(Orders[x]) in Sales model"), doc)
    assert text.endswith(" in Sales model") and "SUM(Orders" not in text


def test_fidelity_counts_default_to_zero_and_only_security_warnings_count_as_such():
    summary = deploys.fidelity_summary({"status": "partial", "counts": {},
                                        "warnings": [{"severity": "warning"}, {"severity": "warning"},
                                                     {"severity": "security"}]})
    assert set(summary["counts"].values()) == {0}
    assert summary["warnings"] == 3 and summary["security_warnings"] == 1


def test_a_profile_that_cant_be_named_is_recorded_as_unknown(tmp_path, monkeypatch):
    def refuse(doc):
        raise ValueError("no profile")
    monkeypatch.setattr(ossie_profiles, "detect_profile", refuse)
    deploys.started(tmp_path, env="test", workspace="W", name="M", mode="update", doc={}, who="me",
                    counts={}, fidelity=None, needs_dax=0)
    [record] = deploys.deployments(tmp_path, "test")
    assert record["profile"] == "unknown"


def _imports(folder, n):
    for _ in range(n):
        deploys.started(folder, env="test", workspace="W", name="M", mode="update", doc={}, who="me",
                        counts={}, fidelity=None, needs_dax=0)


@pytest.mark.parametrize("limit, shown", [(0, 0), (-3, 0), (2, 2)])
def test_the_reader_limit_is_never_below_zero(tmp_path, limit, shown):
    _imports(tmp_path, 3)
    assert len(deploys.deployments(tmp_path, "test", limit=limit)) == shown


def test_the_reader_shows_50_by_default(tmp_path):
    lines = [json.dumps({"id": f"r{i}", "phase": "started", "env": "test", "model": "M"}) for i in range(51)]
    (tmp_path / deploys.FILE).write_text("\n".join(lines) + "\n", encoding="utf-8")
    records = deploys.deployments(tmp_path, "test")
    assert len(records) == 50 and records[0]["id"] == "r50"
