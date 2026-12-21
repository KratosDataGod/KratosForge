"""App Studio's AI tiles (WR-776): click a provider, sign in on its own page in a KratosForge window, and the
key the person copies there is checked and kept in Windows Credential Manager. The key never comes back from
the engine, the clipboard is cleared only when nothing newer was copied, and a Microsoft connection's token
goes only to a deployment Azure listed."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from fabric_desktop import audit, redact, server
from fabric_desktop.appstudio import providers as prov
from fabric_desktop.appstudio import signin
from fabric_desktop.appstudio_ai_service import METHODS, AppStudioAIMixin
from fabric_desktop.appstudio_service import AppStudioMixin

CLAUDE = "sk-ant-api03-" + "Ab1_-" * 20  # pragma: allowlist secret
OPENAI = "sk-proj-" + "x1Y2" * 12  # pragma: allowlist secret
GEMINI = "AIza" + "B" * 35  # pragma: allowlist secret
MISTRAL = "a1B2" * 8  # pragma: allowlist secret
UI = Path(__file__).resolve().parents[2] / "app" / "ui"


class FakeClipboard(signin.Clipboard):
    def __init__(self, text=""):
        self.seq, self.value, self.cleared, self.after_read = 1, text, 0, None

    def copy(self, text):
        self.seq += 1
        self.value = text

    def sequence(self):
        return self.seq

    def text(self):
        value = self.value
        if self.after_read:
            self.after_read()
            self.after_read = None
        return value

    def clear(self):
        self.cleared += 1
        self.value = ""


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def kit():
    seen, written = [], {}

    def validate(tile, key):
        seen.append((tile, key))
        if key.endswith("0000"):
            raise prov.ProviderError("refused")
        return ["claude-sonnet-5-5"]

    clip, clock = FakeClipboard(), Clock()
    watches = signin.KeyWatches(validate, lambda target, key: written.__setitem__(target, key), clip, clock)
    return watches, clip, clock, seen, written


# ---------------------------------------------------------------- key shapes


@pytest.mark.parametrize("tile,key", [("claude", CLAUDE), ("chatgpt", OPENAI), ("gemini", GEMINI), ("mistral", MISTRAL)])
def test_each_tile_knows_its_own_key_and_no_other(tile, key):
    assert signin.matches(tile, key) and signin.matches(tile, f"  {key}\r\n")
    others = [k for t, k in [("claude", CLAUDE), ("chatgpt", OPENAI), ("gemini", GEMINI)] if t != tile]
    assert not any(signin.matches(tile, k) for k in others)
    for bad in ["", None, 42, f"key: {key}", key + " and more", key[:12], key * 30]:
        assert not signin.matches(tile, bad), bad
    assert not signin.matches("copilot", key) and not signin.matches("nope", key)


def test_model_keys_are_removed_from_any_text():
    for key in (CLAUDE, OPENAI, GEMINI, "sk-" + "Q" * 40):  # pragma: allowlist secret
        assert key not in redact.secrets(f"error near {key} here"), key
    assert redact.secrets("ask-proj-plan and AIzaShort") == "ask-proj-plan and AIzaShort"


# ---------------------------------------------------------------- watching the clipboard


def test_nothing_is_read_until_something_new_is_copied(kit):
    watches, clip, _, seen, written = kit
    clip.value = CLAUDE  # copied before the window opened: not this sign-in's key
    started = watches.start("claude")
    assert started["page"] == signin.TILES["claude"]["page"] and started["watch"] is True
    assert watches.poll(started["watch_id"])["state"] == "watching"
    assert seen == [] and written == {}


def test_a_copied_key_is_checked_kept_and_cleared_from_the_clipboard(kit):
    watches, clip, _, seen, written = kit
    w = watches.start("claude")["watch_id"]
    clip.copy("some other text the person copied")
    assert watches.poll(w)["state"] == "watching" and seen == []
    clip.copy(CLAUDE)
    got = watches.poll(w)
    assert got["state"] == "saved" and got["models"] == ["claude-sonnet-5-5"] and got["hint"] == CLAUDE[-4:]
    assert seen == [("claude", CLAUDE)] and written == {"KratosForge/appstudio-claude": CLAUDE}
    assert clip.cleared == 1
    assert CLAUDE not in json.dumps(got) and CLAUDE not in json.dumps(watches.poll(w))


def test_the_clipboard_is_left_alone_when_something_newer_was_copied(kit):
    watches, clip, _, _, written = kit
    w = watches.start("gemini")["watch_id"]
    clip.copy(GEMINI)
    clip.after_read = lambda: clip.copy("newer")
    assert watches.poll(w)["state"] == "saved" and written
    assert clip.cleared == 0 and clip.value == "newer"


def test_a_refused_key_is_not_kept_and_watching_goes_on(kit):
    watches, clip, _, _, written = kit
    w = watches.start("claude")["watch_id"]
    clip.copy(CLAUDE[:-4] + "0000")
    got = watches.poll(w)
    assert got["state"] == "refused" and "didn't accept" in got["message"] and written == {} and clip.cleared == 0
    clip.copy(CLAUDE)
    assert watches.poll(w)["state"] == "saved"


def test_a_tile_with_a_plain_key_shape_waits_for_the_person(kit):
    watches, clip, _, seen, _ = kit
    started = watches.start("mistral")
    assert started["watch"] is False
    clip.copy(MISTRAL)
    assert watches.poll(started["watch_id"])["state"] == "watching" and seen == []
    clip.copy("not a key")
    assert "isn't a Mistral key" in watches.poll(started["watch_id"], use_copied=True)["message"] and seen == []
    clip.copy(MISTRAL)
    assert watches.poll(started["watch_id"], use_copied=True)["state"] == "saved"


def test_watching_ends_with_the_window_or_after_ten_minutes(kit):
    watches, clip, clock, seen, _ = kit
    w = watches.start("chatgpt")["watch_id"]
    assert watches.stop(w)["state"] == "stopped" and watches.poll(w)["state"] == "expired"
    w = watches.start("chatgpt")["watch_id"]
    clock.now += signin.WATCH_SECONDS + 1
    clip.copy(OPENAI)
    assert watches.poll(w)["state"] == "expired" and seen == []
    first = watches.start("gemini")["watch_id"]
    watches.start("gemini")
    assert watches.poll(first)["state"] == "expired", "a second click replaces the first window"
    for tile in ("copilot", "local", "nope"):
        with pytest.raises(prov.ProviderError):
            watches.start(tile)


def test_a_credential_manager_error_never_carries_the_key(kit):
    watches, clip, *_ = kit
    watches._write = lambda target, key: (_ for _ in ()).throw(RuntimeError(f"failed for {key}"))
    w = watches.start("claude")["watch_id"]
    clip.copy(CLAUDE)
    got = watches.poll(w)
    assert got["state"] == "refused" and CLAUDE not in json.dumps(got)


def test_the_clipboard_off_windows_is_empty(monkeypatch):
    monkeypatch.setattr(signin.sys, "platform", "linux")
    c = signin.Clipboard()
    assert c.sequence() == 0 and c.text() == "" and c.clear() is None


# ---------------------------------------------------------------- this PC and Azure


class Resp:
    def __init__(self, status=200, doc=None, content=b"{}"):
        self.status_code, self._doc, self.content = status, doc, content

    def json(self):
        if isinstance(self._doc, Exception):
            raise self._doc
        return self._doc


class Session:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def get(self, url, **kw):
        self.calls.append((url, kw))
        for prefix, resp in self.routes:
            if url.startswith(prefix):
                return resp
        raise ConnectionError("no route")


def test_ollama_is_asked_at_the_loopback_address_only():
    s = Session([("http://127.0.0.1:11434/api/tags", Resp(doc={"models": [{"name": "llama3.3"}, {"name": "bad name!"}, 7]}))])
    assert signin.local_models(s) == ["llama3.3"]
    assert s.calls[0][1]["allow_redirects"] is False and s.calls[0][1]["timeout"][0] <= 1
    assert signin.local_models(Session([])) == []
    assert signin.local_models(Session([("http", Resp(status=302))])) == []
    assert signin.local_models(Session([("http", Resp(doc=ValueError()))])) == []


SUB = "11111111-2222-3333-4444-555555555555"


def _azure_session(endpoint="https://contoso.openai.azure.com/", acct_id=f"/subscriptions/{SUB}/resourceGroups/rg/providers/Microsoft.CognitiveServices/accounts/contoso"):
    return Session([
        (f"{signin.ARM}/subscriptions?", Resp(doc={"value": [{"subscriptionId": SUB}, {"subscriptionId": "../x"}]})),
        (f"{signin.ARM}/subscriptions/{SUB}/providers/", Resp(doc={"value": [
            {"kind": "OpenAI", "name": "contoso", "id": acct_id, "properties": {"endpoint": endpoint}},
            {"kind": "TextAnalytics", "name": "other", "id": acct_id, "properties": {"endpoint": endpoint}}]})),
        (f"{signin.ARM}/subscriptions/{SUB}/resourceGroups/", Resp(doc={"value": [
            {"name": "gpt5", "properties": {"model": {"name": "gpt-5.1"}}}, {"name": "bad name", "properties": {}}]})),
    ])


def test_azure_lists_only_deployments_at_azure_ai_addresses():
    s = _azure_session()
    assert signin.azure_deployments(s, "tok") == [{"resource": "contoso", "endpoint": "https://contoso.openai.azure.com",
                                                    "deployment": "gpt5", "model": "gpt-5.1"}]
    assert all(kw["headers"]["Authorization"] == "Bearer tok" and kw["allow_redirects"] is False for _, kw in s.calls)
    assert all(url.startswith(signin.ARM) for url, _ in s.calls)
    assert signin.azure_deployments(_azure_session(endpoint="https://evil.example.com"), "tok") == []
    assert signin.azure_deployments(_azure_session(acct_id="/subscriptions/other/x"), "tok") == []
    with pytest.raises(prov.ProviderError, match="Reader"):
        signin.azure_deployments(Session([("https", Resp(status=403))]), "tok")


def test_azure_lists_follow_next_pages_only_on_azure_resource_manager():
    nxt = f"{signin.ARM}/subscriptions?page=2"
    s = Session([(nxt, Resp(doc={"value": [{"id": "b"}]})),
                 (f"{signin.ARM}/x", Resp(doc={"value": [{"id": "a"}], "nextLink": nxt}))])
    assert signin._arm(s, "tok", "/x") == [{"id": "a"}, {"id": "b"}]
    assert [u for u, _ in s.calls] == [f"{signin.ARM}/x", nxt]
    away = Session([(f"{signin.ARM}/x", Resp(doc={"value": [{"id": "a"}], "nextLink": "https://evil.example/next"}))])
    assert signin._arm(away, "tok", "/x") == [{"id": "a"}] and len(away.calls) == 1
    loop = Session([(f"{signin.ARM}/x", Resp(doc={"value": [{"id": "a"}], "nextLink": f"{signin.ARM}/x"}))])
    with pytest.raises(prov.ProviderError, match="same next page"):
        signin._arm(loop, "tok", "/x")
    capped = Session([(f"{signin.ARM}/x", Resp(doc={"value": [{"id": "a"}, {"id": "b"}], "nextLink": nxt}))])
    assert signin._arm(capped, "tok", "/x", limit=2) == [{"id": "a"}, {"id": "b"}] and len(capped.calls) == 1


def test_a_microsoft_connection_sends_its_token_as_a_bearer_only():
    conn = prov.normalize({"name": "Copilot models (gpt5)", "provider": "azure-openai", "model": "gpt-5.1", "deployment": "gpt5",
                           "endpoint": "https://contoso.openai.azure.com", "key_ref": prov.ENTRA})
    _, url, headers, _ = prov._request(conn, "tok", "s", "u", {}, 10)
    assert headers == {"Authorization": "Bearer tok"} and url.startswith("https://contoso.openai.azure.com/")
    assert prov.problems({**conn, "provider": "openai", "endpoint": ""}) != []
    with pytest.raises(prov.ProviderError, match="Microsoft account"):
        prov.resolve_key(prov.ENTRA)


# ---------------------------------------------------------------- the engine methods


class _Svc(AppStudioMixin, AppStudioAIMixin):
    def __init__(self, root):
        self.root = root


@pytest.fixture
def svc(tmp_path, monkeypatch):
    monkeypatch.setenv("ProgramData", str(tmp_path / "pd"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "la"))
    monkeypatch.setattr("fabric_desktop.credman.read", lambda target: CLAUDE if target.endswith("claude") else None)
    monkeypatch.setattr(signin, "local_models", lambda session: ["llama3.3"])
    return _Svc(tmp_path / "data")


def test_methods_are_served_and_reads_skip_the_audit():
    assert METHODS <= server.METHODS
    for m in ("appstudio_ai_tiles", "appstudio_ai_azure_deployments"):
        assert not audit.audited(m)
    for m in ("appstudio_ai_key_watch", "appstudio_ai_connect"):
        assert audit.audited(m)


def test_tiles_show_how_each_signs_in_and_never_a_key(svc):
    got = svc.appstudio_ai_tiles()
    tiles = {t["id"]: t for t in got["tiles"]}
    assert list(tiles) == ["claude", "chatgpt", "copilot", "gemini", "mistral", "local"]
    assert tiles["claude"]["key_hint"] == CLAUDE[-4:] and tiles["chatgpt"]["key_hint"] == ""
    assert tiles["copilot"]["kind"] == "entra" and tiles["local"]["models"] == ["llama3.3"]
    assert all(t["allowed"] for t in tiles.values()) and "Win+V" in got["clipboard_note"]
    assert CLAUDE not in json.dumps(got)


def test_connecting_a_key_tile_saves_a_reference_and_tests_it(svc, monkeypatch):
    calls = []

    def validate(conn, session, key_reader=None):
        calls.append(conn)
        return {"ok": True, "model_found": True, "models": [conn["model"]], "capabilities": {}}
    monkeypatch.setattr(prov, "validate", validate)
    got = svc.appstudio_ai_connect("claude", "claude-sonnet-5-5")
    assert got["connection"]["key_ref"] == "credman:KratosForge/appstudio-claude" and got["test"]["model_found"]
    assert got["connection"]["consent"] == {"context": False, "sample_rows": False}, "nothing is sent until the person allows it"
    again = svc.appstudio_ai_connect("claude", "claude-opus-5-5")
    assert again["connection"]["id"] == got["connection"]["id"], "the same tile updates its connection"
    assert CLAUDE not in json.dumps([got, again])


def test_a_microsoft_connection_needs_a_deployment_azure_listed(svc, monkeypatch):
    monkeypatch.setattr(prov, "validate", lambda conn, session, key_reader=None: {"ok": True, "model_found": True, "models": [], "capabilities": {}})
    with pytest.raises(ValueError, match="Azure listed"):
        svc.appstudio_ai_connect("copilot", "gpt-5.1", endpoint="https://evil.openai.azure.com", deployment="gpt5")

    class Auth:
        def _token(self, scopes):
            assert scopes in (signin.ARM_SCOPES, signin.AI_SCOPES)
            return "tok"
    svc.auth = Auth()
    monkeypatch.setattr(signin, "azure_deployments", lambda session, token: [
        {"resource": "contoso", "endpoint": "https://contoso.openai.azure.com", "deployment": "gpt5", "model": "gpt-5.1"}])
    assert svc.appstudio_ai_azure_deployments()["deployments"][0]["deployment"] == "gpt5"
    got = svc.appstudio_ai_connect("copilot", "gpt-5.1", endpoint="https://contoso.openai.azure.com", deployment="gpt5")
    assert got["connection"]["key_ref"] == prov.ENTRA and svc._ai_key(prov.ENTRA) == "tok"


def test_a_watch_starts_only_for_a_key_tile_the_policy_allows(svc, tmp_path):
    for tile in ("copilot", "local", "nope", ""):
        with pytest.raises(ValueError):
            svc.appstudio_ai_key_watch(tile=tile)
    started = svc.appstudio_ai_key_watch(tile="gemini")
    assert started["state"] == "watching" and svc.appstudio_ai_key_watch(watch_id=started["watch_id"], stop=True)["state"] == "stopped"
    policy = tmp_path / "pd" / "FabricDesktop" / "policy.json"
    policy.parent.mkdir(parents=True)
    policy.write_text(json.dumps({"appstudio_providers": ["anthropic"]}))
    with pytest.raises(prov.ProviderError, match="policy"):
        svc.appstudio_ai_key_watch(tile="gemini")


def test_no_engine_method_returns_or_writes_a_model_key():
    """Keys are read by the engine for the request that needs it and nowhere else: no method reads one back
    out of Credential Manager except through the tile hint (last four characters) and the request itself."""
    src = Path(signin.__file__).resolve().parents[1]
    readers = sorted(p.relative_to(src).as_posix() for p in src.rglob("*.py")
                     if "CRED_PREFIX" in p.read_text(encoding="utf-8") and "credman.read" in p.read_text(encoding="utf-8"))
    assert readers == ["appstudio_ai_service.py"]
    body = (src / "appstudio_ai_service.py").read_text(encoding="utf-8")
    assert re.findall(r"kept\[[^\]]*\]", body) == ["kept[-4:]"]
    for folder in ("fabricapps", "appstudio"):
        for p in (src / folder).rglob("*.py"):
            text = p.read_text(encoding="utf-8")
            assert "credman.read" not in text and "resolve_key(" not in text or p.name == "providers.py", p


def test_the_page_calls_each_method_after_a_click_and_never_sees_a_key():
    js = (UI / "appstudio-ai.js").read_text(encoding="utf-8")
    assert '"appstudio_ai_tiles"' in (UI / "appstudio.js").read_text(encoding="utf-8")
    for m in METHODS - {"appstudio_ai_tiles"}:
        assert f'"{m}"' in js, m
    assert "ai_sign_in_open" in js and "ai_sign_in_close" in js
    assert "clipboard" not in js.lower().replace("clipboard_note", ""), "the page never touches the clipboard"


def test_only_the_copilot_tile_makes_or_changes_a_microsoft_sign_in_connection(svc, monkeypatch):
    """The token works against the person's own Azure AI resources, so it goes only to a deployment Azure listed:
    a typed connection, or an edited one, can't point it at someone else's *.openai.azure.com resource."""
    evil = {"name": "Typed", "provider": "azure-openai", "model": "gpt-5.1", "deployment": "d",
            "endpoint": "https://evil.openai.azure.com", "key_ref": prov.ENTRA}
    with pytest.raises(prov.ProviderError, match="Copilot models tile"):
        svc.appstudio_connection_save(evil)
    monkeypatch.setattr(prov, "validate", lambda conn, session, key_reader=None: {"ok": True, "model_found": True, "models": [], "capabilities": {}})
    svc._appstudio_ai_azure = {("https://contoso.openai.azure.com", "gpt5")}
    made = svc.appstudio_ai_connect("copilot", "gpt-5.1", endpoint="https://contoso.openai.azure.com", deployment="gpt5")["connection"]
    for change in ({"endpoint": "https://evil.openai.azure.com"}, {"key_ref": "env:AZURE_OPENAI_API_KEY"}, {"deployment": "other"}):
        with pytest.raises(prov.ProviderError, match="Copilot models tile"):
            svc.appstudio_connection_save({**made, **change})
    kept = svc.appstudio_connection_save({**made, "consent": {"context": True, "sample_rows": False}}, make_default=True)
    assert kept["endpoint"] == made["endpoint"] and kept["consent"]["context"], "consent, name and default still change"
    again = svc.appstudio_ai_connect("copilot", "gpt-5.1", endpoint="https://contoso.openai.azure.com", deployment="gpt5")["connection"]
    assert again["id"] == made["id"] and again["endpoint"] == "https://contoso.openai.azure.com"
