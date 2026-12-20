"""WR-830: a Fabric run refused at once (430 TooManyRequestsForCapacity) read as "Took -1s". Our
started_at is this PC's clock after the request, in whole seconds; Fabric's end can be before it."""

from __future__ import annotations

from fabric_desktop.cloud_service import CloudMixin

STARTED = "2026-12-08T22:10:05+00:00"  # ours, after the POST came back


class Runs(CloudMixin):
    def __init__(self):
        self.audited = []

    def _audit_finished(self, action, reason, seconds, params):
        self.audited.append(seconds)


class Fabric:
    def __init__(self, job):
        self.job = job

    def job_instance(self, ws, item, job):
        return self.job


def refresh(job):
    svc = Runs()
    run = {"job_id": "j1", "workspace_id": "ws1", "item_id": "it1", "status": "NotStarted",
           "started_at": STARTED, "finished_at": None}
    svc._refresh_fabric_runs(Fabric(job), [run])
    return svc, run


def test_fabrics_own_start_is_kept_and_timed_from():
    refused = {"status": "Failed", "startTimeUtc": "2026-12-08T22:10:04.3120000",
               "endTimeUtc": "2026-12-08T22:10:04.5980000",
               "failureReason": {"message": "TooManyRequestsForCapacity"}}
    svc, run = refresh(refused)
    assert run["fabric_started_at"] == "2026-12-08T22:10:04.312000+00:00"
    assert svc.audited == [0.286]


def test_without_fabrics_start_the_time_is_never_below_zero():
    svc, run = refresh({"status": "Failed", "endTimeUtc": "2026-12-08T22:10:04.5980000"})
    assert run["fabric_started_at"] is None
    assert svc.audited == [0.0]
