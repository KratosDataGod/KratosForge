"""Fuzz what App Studio's model connections read (appstudio/providers.py): a connection as the shell sends
it, connections.json and usage.json as they are on disk, and every provider's reply, all seeded mutations
of valid ones (tests/settings_fuzz.py): wrong types, NaN, infinity, huge and negative numbers, deep
nesting, NUL, lone surrogates, addresses urllib can't take apart. Each must be used or refused with
ProviderError, never another exception, and no reply or file may lower the month's recorded spend or
turn the monthly limit off. A fake HTTP session answers; nothing reaches the network."""

from __future__ import annotations

import json
import random
from typing import Any

import pytest

from fabric_desktop.appstudio import providers as pv
from fabric_desktop.appstudio.providers import ConnectionStore, ProviderError

from tests.settings_fuzz import ODD_VALUES, mutations
from tests.test_appstudio_providers import KEY, SCHEMA, Fake, Resp, conn, reader

ODD = ODD_VALUES + [float("-inf"), -1e300, "\ud800", "https://[::1", "http://localhost:99999999", "nul", "con"]


def _connection(provider: str) -> dict[str, Any]:
    return conn(provider, limits={"monthly_limit": 5, "input_price_per_million": 3, "output_price_per_million": 15})


def _replies(provider: str) -> dict[str, Any]:
    body = json.dumps({"pages": []})
    return {"anthropic": {"content": [{"type": "tool_use", "input": {"pages": []}}],
                          "usage": {"input_tokens": 10, "output_tokens": 5}},
            "gemini": {"candidates": [{"content": {"parts": [{"text": body}]}}],
                       "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5}},
            "ollama": {"message": {"content": body}, "prompt_eval_count": 10, "eval_count": 5}}.get(
        provider, {"choices": [{"message": {"content": body}}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}})


def _deep_swaps(valid: dict[str, Any], seed: int, n: int) -> list[tuple[str, Any]]:
    """``valid`` with one value anywhere inside it replaced by an odd one."""
    rnd = random.Random(seed)
    out = []
    for i in range(n):
        doc = json.loads(json.dumps(valid))
        holder: Any = doc
        while True:
            keys = list(holder) if isinstance(holder, dict) else list(range(len(holder)))
            if not keys:
                break
            k = rnd.choice(keys)
            if isinstance(holder[k], (dict, list)) and holder[k] and rnd.random() < 0.7:
                holder = holder[k]
                continue
            holder[k] = rnd.choice(ODD + [[holder[k]], {"x": holder[k]}])
            break
        out.append((f"{i} deep", doc))
    return out


@pytest.mark.parametrize("provider", list(pv.PROVIDERS))
def test_any_connection_is_saved_or_refused(tmp_path, provider):
    store = ConnectionStore(tmp_path)
    valid = _connection(provider)
    cases = [(label, raw) for label, raw in mutations(valid, 1, 60)] + \
        [(label, json.dumps(doc, allow_nan=True).encode("utf-8", "surrogatepass")) for label, doc in _deep_swaps(valid, 2, 80)]
    for label, raw in cases:
        try:
            got = json.loads(raw.decode("utf-8", "surrogatepass"))
        except (ValueError, RecursionError):
            continue
        try:
            assert isinstance(pv.problems(got), list), label
            saved = store.save(got) if isinstance(got, dict) else None
        except ProviderError as exc:
            assert str(exc), label
            continue
        if saved is not None:
            assert pv.problems(saved) == [], label
            limits = saved["limits"]
            assert all(0 <= v < float("inf") for v in limits.values()), (label, limits)


@pytest.mark.parametrize("name", ["connections.json", "usage.json"])
def test_any_store_file_is_used_or_set_aside(tmp_path, name):
    good = _connection("ollama")
    valid = {"connections.json": {"connections": [good], "default": good["id"]},
             "usage.json": {pv._month(): {good["id"]: {"input_tokens": 10, "output_tokens": 5, "cost": 1.5, "requests": 1}}}}[name]
    cases = list(mutations(valid, 3, 80)) + \
        [(label, json.dumps(doc, allow_nan=True).encode("utf-8", "surrogatepass")) for label, doc in _deep_swaps(valid, 4, 120)]
    for n, (label, raw) in enumerate(cases):
        root = tmp_path / str(n)
        root.mkdir()
        if name == "usage.json":
            (root / "connections.json").write_text(json.dumps({"connections": [good], "default": good["id"]}))
        (root / name).write_bytes(raw)
        store = ConnectionStore(root)
        try:
            store.list()
            store.get()
        except ProviderError as exc:
            assert str(exc), label
        used = store.usage(good["id"])
        assert all(0 <= used[k] < float("inf") for k in ("input_tokens", "output_tokens", "cost", "requests")), (label, used)
        store.record(good["id"], 1, 1, 0.5)
        assert store.usage(good["id"])["cost"] >= 0.5, label
        store.save(_connection("openai") | {"name": "Second"})
        store.delete(good["id"])


@pytest.mark.parametrize("provider", list(pv.PROVIDERS))
def test_any_model_reply_is_used_or_refused(tmp_path, provider):
    c = _connection(provider)
    valid = _replies(provider)
    cases = [(label, raw) for label, raw in mutations(valid, 5, 60)] + \
        [(label, json.dumps(doc, allow_nan=True).encode("utf-8", "surrogatepass")) for label, doc in _deep_swaps(valid, 6, 120)]
    cases.append(("deep content", json.dumps(valid).replace(json.dumps(json.dumps({"pages": []}))[1:-1], "[" * 100_000).encode()))
    for n, (label, raw) in enumerate(cases):
        store = ConnectionStore(tmp_path / str(n))
        try:
            out = pv.complete(c, store, Fake(Resp(200, raw)), "Make pages", "a report", SCHEMA, key_reader=reader)
        except ProviderError as exc:
            assert str(exc) and KEY not in str(exc), label
            assert store.usage(c["id"])["requests"] == 0, label
            continue
        assert isinstance(out["result"], dict), label
        used = store.usage(c["id"])
        assert used["input_tokens"] > 0 and used["output_tokens"] >= 0 and used["cost"] >= 0, (label, used)


@pytest.mark.parametrize("endpoint", ["https://[::1", "http://[::1", 5, ["https://api.openai.com/v1"], {"a": 1}, "\x00"])
def test_an_endpoint_that_isnt_a_web_address_is_refused(endpoint):
    found = pv.problems(_connection("openai-compatible") | {"endpoint": endpoint})
    assert any("address" in p for p in found), found


# ---- the cases the runs above found, each failing on main before its fix

@pytest.mark.parametrize("provider", [[], {}, ["ollama"]])
def test_a_provider_that_isnt_text_is_refused(provider):
    assert pv.problems(_connection("ollama") | {"provider": provider}) == [
        f"provider must be one of: {', '.join(pv.PROVIDERS)}."]


@pytest.mark.parametrize("limit", [float("nan"), float("inf")])
def test_a_monthly_limit_that_isnt_finite_is_refused(limit):
    with pytest.raises(ProviderError, match="monthly_limit must be a number of 0 or more"):
        pv.normalize(_connection("ollama") | {"limits": {"monthly_limit": limit}})


@pytest.mark.parametrize("provider, reply", [
    ("anthropic", {"content": ["x"]}),
    ("anthropic", {"content": [{"type": "tool_use", "input": {}}], "usage": {"input_tokens": float("inf")}}),
    ("gemini", {"candidates": [{"content": {"parts": ["x"]}}]}),
    ("openai", {"choices": [{"message": {"content": "[" * 100_000}}]}),
])
def test_a_reply_of_the_wrong_shape_is_refused_by_name(provider, reply):
    with pytest.raises(ProviderError, match="wasn't the JSON object"):
        pv._parse(provider, reply)


def test_a_reply_nested_too_deeply_is_refused_by_name():
    with pytest.raises(ProviderError, match="wasn't JSON"):
        pv._send(Fake(Resp(200, b"[" * 100_000)), "GET", "https://api.openai.com/v1/models", {}, None, "")


def test_negative_token_counts_in_a_reply_dont_lower_the_months_spend(tmp_path):
    c = _connection("openai")
    store = ConnectionStore(tmp_path)
    store.record(c["id"], 1000, 1000, 1.0)
    reply = {"choices": [{"message": {"content": json.dumps({"pages": []})}}],
             "usage": {"prompt_tokens": -10_000_000, "completion_tokens": -10_000_000}}
    pv.complete(c, store, Fake(Resp(200, reply)), "Make pages", "a report", SCHEMA, key_reader=reader)
    assert store.usage(c["id"])["cost"] >= 1.0


@pytest.mark.parametrize("row", [{"cost": float("nan")}, {"cost": "x"}, {"input_tokens": 1e400}, 5, []])
def test_a_damaged_usage_row_counts_as_zero_and_is_rewritten(tmp_path, row):
    c = _connection("ollama")
    (tmp_path / "usage.json").write_text(json.dumps({pv._month(): {c["id"]: row}}))
    store = ConnectionStore(tmp_path)
    assert store.usage(c["id"])["cost"] == 0
    store.record(c["id"], 1, 1, 0.25)
    assert store.usage(c["id"]) | {"month": ""} == {"input_tokens": 1, "output_tokens": 1, "cost": 0.25, "requests": 1,
                                                     "month": ""}


def test_connection_entries_that_arent_connections_are_kept_but_not_used(tmp_path):
    good = _connection("ollama")
    noid = {k: v for k, v in _connection("ollama").items() if k != "id"} | {"name": "No id"}
    (tmp_path / "connections.json").write_text(json.dumps({"connections": ["x", noid, good], "default": "gone"}))
    store = ConnectionStore(tmp_path)
    with pytest.raises(ProviderError, match="isn't there any more"):
        store.get()
    assert store.get(good["id"])["id"] == good["id"]
    store.save(_connection("openai") | {"name": "Second"})
    store.delete(good["id"])
    assert json.loads((tmp_path / "connections.json").read_text())["connections"][0] == "x"
