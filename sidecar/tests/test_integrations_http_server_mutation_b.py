"""Mutation-testing kills for integrations/http_server.py (docs/quality/mutation/batch-581.md):
where the per-tool maps are pruned, which parent process ids are followed, and which
setting serve names when the organization turned the local API off."""

from __future__ import annotations

import json
import os
from types import SimpleNamespace

import pytest

from fabric_desktop.integrations import http_server, peer
from fabric_desktop.integrations.core import IntegrationError
from fabric_desktop.integrations.store import IntegrationStore
from tests.module_time import own_module


def test_the_rate_limiter_prunes_once_it_holds_more_than_256_tools():
    now = [0.0]
    limiter = http_server.RateLimiter(rate=1.0, burst=2, clock=lambda: now[0])
    for n in range(255):
        assert limiter.allow(f"tool-{n}")
    now[0] = 1000.0  # every one of them has filled up again
    assert limiter.allow("tool-255")
    assert len(limiter._buckets) == 256  # at the limit, nothing is let go yet
    assert limiter.allow("tool-256")  # the 257th: a prune runs, and only the two not yet full are kept
    assert list(limiter._buckets) == ["tool-255", "tool-256"]


@pytest.mark.skipif(os.name == "nt", reason="the parent is checked with os.kill off Windows")
def test_a_parent_of_id_1_is_checked_like_any_other(monkeypatch):
    """Only 0 or below means "no parent to follow"; id 1 is a real process id, and asked about."""
    asked = []

    def gone(pid, sig):
        asked.append((pid, sig))
        raise ProcessLookupError(pid)

    monkeypatch.setattr(own_module(monkeypatch, http_server, "os"), "kill", gone)
    assert http_server._parent_alive(1) is False
    assert asked == [(1, 0)]
    assert http_server._parent_alive(0) is True


@pytest.fixture
def serving(tmp_path, monkeypatch):
    monkeypatch.setenv("ProgramData", str(tmp_path / "programdata"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    root = tmp_path / "data"
    store = IntegrationStore.at(root)
    store.set_setting("enabled", True)
    store.set_setting("http_enabled", True)
    monkeypatch.setattr("fabric_desktop.service.data_dir", lambda: root)
    monkeypatch.setattr(peer, "checked", lambda: False)

    def must_not_start():
        raise AssertionError("serve went past its switches")
    monkeypatch.setattr("fabric_desktop.integrations.registry.default_registry", must_not_start)
    return store


@pytest.mark.parametrize("policy, key", [({"integrations": False}, "integrations"),
                                         ({"integrations": False, "integrations_http": False}, "integrations"),
                                         ({"integrations_http": False}, "integrations_http")])
def test_serve_names_the_setting_the_organization_turned_off(serving, tmp_path, capsys, policy, key):
    folder = tmp_path / "programdata" / "FabricDesktop"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "policy.json").write_text(json.dumps(policy), encoding="utf-8")
    assert http_server.serve(1) == 2
    assert f"Ask IT to change {key} in " in capsys.readouterr().err


def test_the_server_never_takes_the_callers_address_from_proxy_headers():
    async def app(scope, receive, send):  # pragma: no cover - never called
        pass

    cfg = http_server.server_config(app, 5555)
    assert cfg.proxy_headers is False and cfg.server_header is False
    cfg.load()
    assert "ProxyHeaders" not in type(cfg.loaded_app).__name__


def test_after_a_prune_that_kept_many_the_next_waits_until_the_map_doubles():
    now = [0.0]
    limiter = http_server.RateLimiter(rate=1.0, burst=2, clock=lambda: now[0])
    for n in range(514):  # a prune at the 257th keeps all 257 (none has filled up): the next is past 514
        assert limiter.allow(f"tool-{n}")
    assert len(limiter._buckets) == 514
    now[0] = 1000.0
    assert limiter.allow("tool-514")  # the 515th: past twice what the last prune kept
    assert list(limiter._buckets) == ["tool-514"]


def test_a_prune_keeps_a_bucket_that_has_not_filled_up_yet():
    """Half a token back after 0.8 s at 0.5 a second: still below the burst, so it is kept."""
    now = [1000.0]
    limiter = http_server.RateLimiter(rate=0.5, burst=2, clock=lambda: now[0])
    for n in range(256):
        assert limiter.allow(f"tool-{n}")
    now[0] = 1000.8
    assert limiter.allow("tool-256")  # the 257th: a prune runs, and lets go of none
    assert len(limiter._buckets) == 257


def test_a_prune_of_refusals_keeps_the_ones_still_in_their_window(monkeypatch):
    monkeypatch.setattr(http_server, "PRUNE_AT", 2)
    monkeypatch.setattr(http_server, "REFUSED_EVERY", 3600.0)
    lines = []
    guard = http_server.Guard(None, None, 1, http_server.RateLimiter(),
                              SimpleNamespace(audit=lambda *a: lines.append(a)))
    err, scope = IntegrationError("rate_limited", "Too many requests."), {"method": "POST", "path": "/x"}
    for n in range(5):
        guard._audit(scope, err, {"id": f"tool-{n}"})
    assert len(lines) == 5
    assert len(guard._refused) == 5  # each was written just now, so none is let go
