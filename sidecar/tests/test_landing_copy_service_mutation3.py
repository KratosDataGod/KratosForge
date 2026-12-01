"""Copy jobs for source requests (central/landing_copy_service.py): a test that adds a kill to main's
test_landing_copy_service_mutation.py. When the admin API can't confirm a landing workspace is gone,
because it refuses or times out, the answer is False, not None. Fabric is a fake; no tenant is called."""

from __future__ import annotations

import pytest

from fabric_desktop.fabric_api import FabricError
from tests.test_landing_copy_requests import WS, AdminApi, api, svc, who  # noqa: F401 - fixtures


@pytest.mark.parametrize("admin", [FabricError("Forbidden", code="Denied", status=403), TimeoutError("slow")])
def test_an_admin_api_that_cant_confirm_answers_false(svc, admin):  # noqa: F811
    svc._fabric_admin = lambda write=False: AdminApi(admin)
    assert svc._lc_workspace_gone(WS) is False
