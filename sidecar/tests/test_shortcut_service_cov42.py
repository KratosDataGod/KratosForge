"""The shortcut command center: the branches the other tests leave. An environment with only layer workspaces,
a lakehouse whose roles are read once for both ends of a shortcut, a target workspace whose roles can't be
seen, and the same platform problem said once. Fabric and the platform are stand-ins; nothing reaches them."""

from types import SimpleNamespace

from fabric_desktop.fabric_api import FabricError

from test_shortcut_center import svc  # noqa: F401 - svc is the fixture
from test_shortcut_service_paths import ASSIGNMENTS, ROW, Broken


def test_an_environment_with_only_layer_workspaces_places_and_pairs_just_those(svc, monkeypatch):  # noqa: F811
    project = SimpleNamespace(environments={
        "dev": {"workspaces": {"gold": {"id": "w-dev-gold"}}},  # no main workspace of its own
        "prod": {"workspace_id": "w-prod", "workspaces": {"gold": {"id": "w-prod-gold"}}}})
    monkeypatch.setattr(type(svc), "_project", lambda self: project, raising=False)
    monkeypatch.setattr(type(svc), "_platform_config", lambda self: {})
    assert svc._sc_envs() == {"w-dev-gold": "dev", "w-prod": "prod", "w-prod-gold": "prod"}
    # The main workspaces make no pair (prod alone); the gold layer pairs dev with prod.
    assert svc._sc_env_groups() == [{"dev": "w-dev-gold", "prod": "w-prod-gold"}]


class Fabric:
    def list_role_assignments(self, ws):
        if ws == "ws-hidden":
            raise FabricError("403", "InsufficientPrivileges", 403)
        return ASSIGNMENTS


def test_a_lakehouse_at_both_ends_has_its_roles_read_once(svc, monkeypatch):  # noqa: F811
    monkeypatch.setattr(type(svc), "fabric", property(lambda self: Fabric()), raising=False)
    asked = []
    svc.api.list_data_access_roles = lambda ws, item: asked.append((ws, item)) or []
    loop = ROW | {"workspace_id": "ws-dev", "item_id": "lh-1", "target_path": "Tables/dbo/customer"}
    out = svc.shortcut_readers(loop)
    assert asked == [("ws-dev", "lh-1")]  # the second end read from the run's cache
    assert out["here"] is not None and out["target"] is not None and not out["partial"]


def test_a_target_workspace_whose_roles_cant_be_seen_compares_with_nothing(svc, monkeypatch):  # noqa: F811
    monkeypatch.setattr(type(svc), "fabric", property(lambda self: Fabric()), raising=False)
    asked = []
    svc.api.list_data_access_roles = lambda ws, item: asked.append((ws, item)) or []
    out = svc.shortcut_readers(ROW | {"workspace_id": "ws-hidden"})
    assert asked == [("ws-dev", "lh-1")]  # the target's own roles aren't asked for
    assert {r["id"] for r in out["readers"]} == {"u1"}
    assert out["target"] is None and out["gap"] is None and not out["partial"]
    seen = svc.shortcut_readers(ROW)
    assert seen["target"] is not None  # the contrast: a target that can be seen is compared


def test_the_same_risk_problem_is_said_once(svc, monkeypatch):  # noqa: F811
    monkeypatch.setattr(type(svc), "_catalog", lambda self: Broken())
    problems: list[str] = []
    assert svc._sc_accepted(problems) == []
    assert svc._sc_accepted(problems) == []
    assert problems == ["The platform couldn't list shortcut risks: the platform didn't answer"]
