"""Mutation batch 688: model_bpa_share.py. The run's scope is sorted, compact JSON with anything that
isn't plain JSON written as its redacted text; the run id and a hashed rule id have fixed lengths; the
message for a model with no check names it; a finding with no category says nothing about one; and a
finding with no description recommends by its rule's name."""

from __future__ import annotations

import hashlib
import json

import pytest

from fabric_desktop import model_bpa_share

TOKEN = "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.c2lnbmF0dXJl"  # pragma: allowlist secret (made up, for the redaction test)


class _Version:
    def __str__(self) -> str:
        return f"0.17.1 {TOKEN}"


def _status(**last):
    return {"model": "SM_Gold", "model_id": "m1", "env": "test", "workspace_id": "w1",
            "last": {"request_id": "bpa-1", "checked_at": "2026-11-23T10:00:00+00:00", "package": "sll",
                     "version": "0.17.1", "findings": [], **last}}


def test_the_scope_is_sorted_compact_json():
    scope = model_bpa_share.analysis_rows(_status())["run"]["scope"]
    assert scope == ('{"env":"test","model":"SM_Gold","package":"sll","request_id":"bpa-1",'
                     '"version":"0.17.1"}')


def test_a_value_that_isnt_json_is_written_as_its_text_with_secrets_removed():
    scope = model_bpa_share.analysis_rows(_status(version=_Version()))["run"]["scope"]
    version = json.loads(scope)["version"]
    assert version.startswith("0.17.1 ") and TOKEN not in scope and "eyJ" not in scope


def test_the_run_id_is_bpa_and_16_hex_of_the_model_and_request():
    raw = json.dumps(["m1", "bpa-1"], separators=(",", ":")).encode()
    assert model_bpa_share.run_id("m1", "bpa-1") == "bpa-" + hashlib.sha256(raw).hexdigest()[:16]
    assert len(model_bpa_share.run_id("m1", "bpa-1")) == 20


def test_a_rule_name_with_no_letters_is_12_hex_of_its_hash():
    assert model_bpa_share.rule_id(" !!! ") == "bpa.r-" + hashlib.sha256(b"!!!").hexdigest()[:12]


def test_a_model_with_no_finished_check_is_named_in_the_message():
    with pytest.raises(ValueError, match=r"^SM_Gold has no finished check to share\."):
        model_bpa_share.analysis_rows({"model": "SM_Gold", "last": {}})
    with pytest.raises(ValueError, match=r"^The model has no finished check to share\."):
        model_bpa_share.analysis_rows({"last": {}})


def test_a_finding_with_no_category_or_description():
    f = {"severity": "Warning", "rule": "Mark primary keys", "object_type": "Column", "object": "'Dim'[k]"}
    rows = model_bpa_share.analysis_rows(_status(findings=[f]))
    assert rows["findings"][0]["detail"] == "Object: Column 'Dim'[k]."
    assert rows["recommendations"][0]["reason"].startswith("Mark primary keys If KratosForge built this model")
    with_category = model_bpa_share.analysis_rows(_status(findings=[f | {"category": "Formatting"}]))
    assert with_category["findings"][0]["detail"] == "Category: Formatting. Object: Column 'Dim'[k]."
