"""More live test harness (livetest.py) tests, from a mutation run (docs/quality/mutation/batch-715.md): a bad
token refused with 403, a notebook run polled at exactly its deadline, the minutes a run that never ends
names, a model check that saved nothing, a made-up pipeline run with the wrong reason, a lakehouse already
gone, and the two concurrent writers starting together. Fabric and OneLake are the fakes of the main
tests; nothing reaches a tenant."""

from __future__ import annotations

import logging

import pytest
import requests

from fabric_desktop import livetest
from fabric_desktop.fabric_api import FabricError
from tests.test_livetest import BpaFabric, Files, ItemFabric, by_id, extra_harness
from tests.test_livetest_cov3 import ACCEPTED
from tests.test_livetest_mutation import _Recording


def _harness(tmp_path, **kw):
    test = extra_harness(tmp_path, **kw)
    test.lakehouse_id = "lh-1"
    return test


class _Refused403:
    def list(self, ws, lh, folder):
        resp = requests.Response()
        resp.status_code = 403
        raise requests.HTTPError("403", response=resp)


def test_a_bad_token_refused_with_403_passes(tmp_path):
    test = _harness(tmp_path)
    test.bad_token_files = _Refused403()
    assert test._bad_token() == "Refused with 403."


def test_a_notebook_run_at_exactly_its_deadline_is_polled_again(tmp_path):
    fabric = _Recording(statuses=["InProgress", "Completed"])
    slept = []
    ticks = iter([0.0, float(livetest._RUN_TIMEOUT)])
    test = _harness(tmp_path, fabric=fabric, clock=lambda: next(ticks), sleep=slept.append)
    test.notebook_id = "nb-1"
    assert test._notebook_run() == "Job job-1 completed in Fabric."
    assert slept == [10] and not [c for c in fabric.calls if c[0] == "cancel_job"]


def test_a_notebook_run_past_its_deadline_names_thirty_minutes(tmp_path):
    fabric = _Recording(statuses=["InProgress"])
    ticks = iter([0.0, 1801.0])
    test = _harness(tmp_path, fabric=fabric, clock=lambda: next(ticks))
    test.notebook_id = "nb-1"
    with pytest.raises(RuntimeError) as err:
        test._notebook_run()
    assert str(err.value) == "Job job-1 hadn't finished after 30 minutes; cancelled it."
    assert ("cancel_job", "job-1") in fabric.calls


def test_a_model_check_that_never_finishes_names_thirty_minutes(tmp_path):
    ticks = iter(range(0, 10**6, 600))
    files = Files()
    fabric = BpaFabric(files, saves=lambda p: {"rows": []}, job_status="InProgress")
    result = extra_harness(tmp_path, fabric, extra=("model.bpa",), files=files, run_in_fabric=True,
                           clock=lambda: next(ticks)).run()
    check = by_id(result)["model.bpa"]
    assert check["status"] == "failed"
    assert "Job job-bpa hadn't finished after 30 minutes; cancelled it." in check["detail"]


def test_a_model_check_that_completed_but_saved_nothing_fails_with_the_reason(tmp_path):
    files = Files()
    fabric = BpaFabric(files, job_status="Completed")
    check = by_id(extra_harness(tmp_path, fabric, extra=("model.bpa",), files=files, run_in_fabric=True).run())["model.bpa"]
    assert check["status"] == "failed"
    assert "Job job-bpa ended Completed and saved no findings." in check["detail"]


def test_a_made_up_run_not_verified_for_another_reason_fails_the_mailbox_check(tmp_path, monkeypatch):
    answers = iter([ACCEPTED | {"pipeline_run": {"verified": False, "detail": "Fabric was busy"}}])
    monkeypatch.setattr(livetest, "_status", lambda control, rid: next(answers))
    test = _harness(tmp_path)
    control = test.mailbox_control()
    test.mailbox_control = lambda: control
    with pytest.raises(RuntimeError, match="made-up pipeline run wasn't reported as not found"):
        test._pipeline_mailbox()


class _GoneFabric(ItemFabric):
    def get_lakehouse(self, ws, lh_id):
        raise FabricError("GET failed with 404", "SomethingElse", 404)


def test_a_lakehouse_answering_404_with_another_code_is_already_gone(tmp_path):
    test = _harness(tmp_path, fabric=_GoneFabric())
    assert test._delete({"kind": "lakehouse", "id": "lh-9", "name": "fdlt_run1"}) == "Already gone."


def test_the_two_concurrent_writers_start_together(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger=livetest.__name__)
    test = _harness(tmp_path)
    assert test._delta_concurrent().startswith("Both commits are there (version 2, 101 rows")
    assert "started without the other" not in caplog.text
