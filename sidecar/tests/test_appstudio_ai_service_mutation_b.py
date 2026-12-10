"""More App Studio AI tile tests (appstudio_ai_service.py), from a mutation run
(docs/quality/mutation/batch-730.md): which connections each tile lists, what the policy allows, a key
check's models, a watch's poll and stop, a connection saved as the default without taking over another of
the same provider, and the refusals for an unknown tile and a missing sign-in. No provider is reached: the
check, the key store and Azure are stand-ins."""

from __future__ import annotations

import json
from typing import Any

import pytest

from fabric_desktop.appstudio import providers as prov
from fabric_desktop.appstudio import signin
from fabric_desktop.auth import SignInRequired
from tests.test_appstudio_ai import svc  # noqa: F401 - fixture


@pytest.fixture
def checked(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def validate(conn: dict[str, Any], session: Any, key_reader: Any = None) -> dict[str, Any]:
        calls.append(conn)
        return {"ok": True, "model_found": True, "models": ["claude-sonnet-5-5", "claude-opus-5-5", "embed-x"],
                "capabilities": {}}
    monkeypatch.setattr(prov, "validate", validate)
    return calls


def _copilot(svc: Any) -> dict[str, Any]:  # noqa: F811
    return svc._appstudio_save_connection(prov.normalize({
        "name": "Copilot models (gpt5)", "provider": "azure-openai", "model": "gpt-5.1", "deployment": "gpt5",
        "endpoint": "https://contoso.openai.azure.com", "key_ref": prov.ENTRA}), False)


def test_each_tile_lists_only_its_own_connections(svc: Any, checked: Any) -> None:  # noqa: F811
    mine = svc.appstudio_connection_save({"name": "Mine", "provider": "anthropic", "model": "claude-x",
                                          "key_ref": "credman:KratosForge/mine"})
    claude = svc.appstudio_ai_connect("claude", "claude-sonnet-5-5")["connection"]
    copilot = _copilot(svc)
    tiles = {t["id"]: t for t in svc.appstudio_ai_tiles()["tiles"]}
    assert tiles["claude"]["connections"] == [claude["id"]]
    assert tiles["copilot"]["connections"] == [copilot["id"]]
    assert tiles["chatgpt"]["connections"] == [] and tiles["local"]["connections"] == []
    assert mine["id"] not in json.dumps([t["connections"] for t in tiles.values()])


def test_connecting_a_tile_leaves_another_connection_of_its_provider_alone(svc: Any, checked: Any) -> None:  # noqa: F811
    mine = svc.appstudio_connection_save({"name": "Mine", "provider": "anthropic", "model": "claude-x",
                                          "key_ref": "credman:KratosForge/mine"})
    claude = svc.appstudio_ai_connect("claude", "claude-sonnet-5-5")["connection"]
    assert claude["id"] != mine["id"]
    kept = {c["id"]: c for c in svc._appstudio_store().list()["connections"]}
    assert kept[mine["id"]]["name"] == "Mine" and kept[mine["id"]]["model"] == "claude-x"


def test_a_tile_connection_is_saved_as_the_default_unless_asked_not_to(svc: Any, checked: Any) -> None:  # noqa: F811
    seen: list[bool] = []
    save = svc.appstudio_connection_save

    def recording(conn: dict[str, Any], make_default: bool = False) -> dict[str, Any]:
        seen.append(make_default)
        return save(conn, make_default=make_default)
    svc.appstudio_connection_save = recording
    svc.appstudio_ai_connect("claude", "claude-sonnet-5-5")
    svc.appstudio_ai_connect("chatgpt", "gpt-5.1", make_default=False)
    assert seen == [True, False]


def _policy(tmp_path: Any, doc: dict[str, Any]) -> None:
    path = tmp_path / "pd" / "FabricDesktop" / "policy.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding="utf-8")


def test_a_tile_is_allowed_only_when_the_policy_allows_its_provider(svc: Any, tmp_path: Any) -> None:  # noqa: F811
    _policy(tmp_path, {"appstudio_providers": ["anthropic", "ollama"]})
    allowed = {t["id"]: t["allowed"] for t in svc.appstudio_ai_tiles()["tiles"]}
    assert allowed == {"claude": True, "chatgpt": False, "copilot": False, "gemini": False, "mistral": False, "local": True}
    _policy(tmp_path, {"appstudio_models": False})
    assert not any(t["allowed"] for t in svc.appstudio_ai_tiles()["tiles"])


def test_a_key_check_gives_the_models_the_tile_offers(svc: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    seen: list[tuple[dict[str, Any], str]] = []

    def validate(conn: dict[str, Any], session: Any, key_reader: Any = None) -> dict[str, Any]:
        seen.append((conn, key_reader(conn["key_ref"])))
        return {"models": ["claude-sonnet-5-5", "embed-x"]}
    monkeypatch.setattr(prov, "validate", validate)
    got = svc._ai_check_key("claude", "the-key")
    assert got == signin.pick_models("claude", ["claude-sonnet-5-5", "embed-x"]) and got
    assert seen[0][1] == "the-key" and seen[0][0]["key_ref"] == signin.key_ref("claude")


class _Watches:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []

    def poll(self, watch_id: str, use_copied: bool = False) -> dict[str, Any]:
        self.calls.append(("poll", watch_id, use_copied))
        return {"watch_id": watch_id, "state": "watching"}

    def stop(self, watch_id: str) -> dict[str, Any]:
        self.calls.append(("stop", watch_id))
        return {"watch_id": watch_id, "state": "stopped"}


def test_a_watch_is_polled_without_the_clipboard_unless_asked_and_stopped_by_id(svc: Any) -> None:  # noqa: F811
    watches = svc._appstudio_ai_watches = _Watches()
    assert svc.appstudio_ai_key_watch(watch_id="w1") == {"watch_id": "w1", "state": "watching"}
    assert svc.appstudio_ai_key_watch(watch_id="w1", use_copied=1) == {"watch_id": "w1", "state": "watching"}
    assert svc.appstudio_ai_key_watch(watch_id="w1", stop=True)["state"] == "stopped"
    assert watches.calls == [("poll", "w1", False), ("poll", "w1", True), ("stop", "w1")]


def test_an_unknown_tile_cant_be_connected(svc: Any) -> None:  # noqa: F811
    with pytest.raises(ValueError, match="Choose one of the AI tiles."):
        svc.appstudio_ai_connect("nope", "m")


def test_listing_azure_deployments_needs_the_microsoft_sign_in(svc: Any) -> None:  # noqa: F811
    class Auth:
        def _token(self, scopes: Any) -> str:
            raise SignInRequired("signed out")
    svc.auth = Auth()
    with pytest.raises(prov.ProviderError, match="Sign in to KratosForge with your Microsoft account first."):
        svc.appstudio_ai_azure_deployments()
