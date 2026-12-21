"""appstudio/signin.py paths its first mutation run (batch 717, docs/quality/mutation/batch-717.md) left
untested: the Windows clipboard read (with a stand-in for its Windows calls, so it runs on any OS), the
watch window's edges, which tiles watch, the model order offered, Ollama's limits, and Azure Resource
Manager's limits and refusals. Nothing here reaches a provider, Azure or a real clipboard."""

from __future__ import annotations

import ctypes

import pytest

from fabric_desktop.appstudio import providers as prov
from fabric_desktop.appstudio import signin

from test_appstudio_ai import CLAUDE, OPENAI, SUB, Clock, FakeClipboard, Resp, Session


@pytest.fixture
def kit():
    written = {}
    clip, clock = FakeClipboard(), Clock()
    watches = signin.KeyWatches(lambda tile, key: ["m1"], lambda target, key: written.__setitem__(target, key), clip, clock)
    return watches, clip, clock, written


# ---------------------------------------------------------------- the Windows clipboard, stood in for


class User32:
    def __init__(self, available=True, opens=True, handle=5):
        self.available, self.opens, self.handle = available, opens, handle
        self.asked, self.opened, self.closed, self.emptied = [], 0, 0, 0
        self.GetClipboardData = lambda fmt: self._data(fmt)   # a function: Clipboard sets its restype

    def GetClipboardSequenceNumber(self):
        return 7

    def IsClipboardFormatAvailable(self, fmt):
        self.asked.append(fmt)
        return self.available and fmt == 13

    def OpenClipboard(self, owner):
        self.opened += 1
        return self.opens

    def CloseClipboard(self):
        self.closed += 1

    def EmptyClipboard(self):
        self.emptied += 1

    def _data(self, fmt):
        return self.handle if fmt == 13 else 0


class Kernel32:
    def __init__(self, size=100, ptr=9):
        self.size, self.ptr, self.unlocked = size, ptr, 0
        self.GlobalLock = lambda h: self.ptr
        self.GlobalSize = lambda h: self.size
        self.GlobalUnlock = lambda h: self._unlock(h)

    def _unlock(self, h):
        self.unlocked += 1


class WinDll:
    def __init__(self, user32, kernel32):
        self.user32, self.kernel32 = user32, kernel32


@pytest.fixture
def windows(monkeypatch):
    def setup(text="hello", **kw):
        user32 = User32(**{k: v for k, v in kw.items() if k in ("available", "opens", "handle")})
        kernel32 = Kernel32(**{k: v for k, v in kw.items() if k in ("size", "ptr")})
        monkeypatch.setattr(signin.sys, "platform", "win32")
        monkeypatch.setattr(ctypes, "windll", WinDll(user32, kernel32), raising=False)
        monkeypatch.setattr(ctypes, "wstring_at", lambda ptr: text)
        return user32, kernel32
    return setup


def test_the_windows_clipboard_gives_its_sequence_number(windows):
    windows()
    assert signin.Clipboard().sequence() == 7


def test_the_windows_clipboard_reads_unicode_text_and_closes(windows):
    user32, kernel32 = windows("sk-key")
    assert signin.Clipboard().text() == "sk-key"
    assert user32.asked == [13] and user32.opened == 1 and user32.closed == 1 and kernel32.unlocked == 1


def test_no_unicode_text_on_the_clipboard_is_never_opened(windows):
    user32, _ = windows(available=False)
    assert signin.Clipboard().text() == ""
    assert user32.opened == 0


def test_a_clipboard_that_wont_open_reads_as_empty(windows):
    user32, _ = windows(opens=False)
    assert signin.Clipboard().text() == "" and user32.closed == 0


@pytest.mark.parametrize("kw", [{"handle": 0}, {"size": 1027}, {"ptr": 0}])
def test_no_data_too_much_data_or_no_lock_reads_as_empty_and_closes(windows, kw):
    user32, _ = windows(**kw)
    assert signin.Clipboard().text() == ""
    assert user32.closed == 1


def test_text_of_513_characters_is_read_and_cut_there(windows):
    user32, kernel32 = windows("k" * 600, size=1026)      # (512 + 1) * 2 bytes: still read
    assert signin.Clipboard().text() == "k" * 513
    assert kernel32.unlocked == 1 and user32.closed == 1


def test_clearing_the_windows_clipboard_empties_it_and_closes(windows):
    user32, _ = windows()
    signin.Clipboard().clear()
    assert user32.emptied == 1 and user32.closed == 1
    shut, _ = windows(opens=False)
    signin.Clipboard().clear()
    assert shut.emptied == 0 and shut.closed == 0


# ---------------------------------------------------------------- key shapes and watches


def test_a_key_padded_to_512_characters_is_looked_at_and_513_is_not():
    assert signin.matches("claude", CLAUDE.center(512))
    assert not signin.matches("claude", CLAUDE.center(513))


def test_which_tiles_watch_the_clipboard():
    assert {k: v["watch"] for k, v in signin.TILES.items()} == {
        "claude": True, "chatgpt": True, "copilot": False, "gemini": True, "mistral": False, "local": False}


def test_a_chatgpt_key_is_found_without_a_click(kit):
    watches, clip, _, written = kit
    w = watches.start("chatgpt")["watch_id"]
    clip.copy(OPENAI)
    assert watches.poll(w)["state"] == "saved" and written == {f"{signin.CRED_PREFIX}chatgpt": OPENAI}


def test_a_watch_id_is_16_hex_digits(kit):
    watches, *_ = kit
    w = watches.start("claude")["watch_id"]
    assert len(w) == 16 and int(w, 16) >= 0


def test_watching_lasts_exactly_ten_minutes(kit):
    watches, _, clock, _ = kit
    w = watches.start("claude")["watch_id"]
    clock.now += 600
    assert watches.poll(w)["state"] == "watching"
    clock.now += 1
    assert watches.poll(w)["state"] == "expired"


def test_a_saved_key_stays_saved_after_ten_minutes(kit):
    watches, clip, clock, _ = kit
    w = watches.start("claude")["watch_id"]
    clip.copy(CLAUDE)
    assert watches.poll(w)["state"] == "saved"
    clock.now += 700
    got = watches.poll(w)
    assert got["state"] == "saved" and got["hint"] == CLAUDE[-4:] and got["models"] == ["m1"]


def test_a_window_closed_while_its_key_is_checked_is_expired():
    clip, box = FakeClipboard(), {}

    def validate(tile, key):
        box["watches"].stop(box["id"])
        return ["m1"]

    watches = signin.KeyWatches(validate, lambda target, key: None, clip, Clock())
    box["watches"], box["id"] = watches, watches.start("claude")["watch_id"]
    clip.copy(CLAUDE)
    got = watches.poll(box["id"])
    assert got["state"] == "expired" and "closed" in got["message"]


def test_models_offered_are_the_suggested_ones_seen_first_in_their_order_then_the_rest():
    seen = ["zeta", "claude-opus-5-5", "alpha", "claude-sonnet-5-5"]
    assert signin.pick_models("claude", seen) == ["claude-sonnet-5-5", "claude-opus-5-5", "zeta", "alpha"]
    assert signin.pick_models("claude", []) == []


# ---------------------------------------------------------------- Ollama


def test_ollama_is_asked_with_a_short_connect_and_read_time():
    s = Session([("http://127.0.0.1:11434/api/tags", Resp(doc={"models": []}))])
    signin.local_models(s)
    assert s.calls[0][1]["timeout"] == (1, 2)


def test_an_ollama_answer_that_isnt_200_gives_no_models_even_with_a_list():
    doc = {"models": [{"name": "llama3.3"}]}
    assert signin.local_models(Session([("http", Resp(status=500, doc=doc))])) == []


def test_an_ollama_answer_of_a_million_bytes_is_read_and_one_more_is_not():
    doc = {"models": [{"name": "llama3.3"}]}
    assert signin.local_models(Session([("http", Resp(doc=doc, content=b"x" * 1_000_000))])) == ["llama3.3"]
    assert signin.local_models(Session([("http", Resp(doc=doc, content=b"x" * 1_000_001))])) == []


def test_at_most_50_local_models_are_listed():
    doc = {"models": [{"name": f"model{i}"} for i in range(60)]}
    assert signin.local_models(Session([("http", Resp(doc=doc))])) == [f"model{i}" for i in range(50)]


# ---------------------------------------------------------------- Azure Resource Manager


def test_an_arm_list_stops_at_50_entries_by_default():
    s = Session([(f"{signin.ARM}/x", Resp(doc={"value": [{"id": i} for i in range(60)]}))])
    assert signin._arm(s, "tok", "/x") == [{"id": i} for i in range(50)]


def test_an_arm_list_follows_at_most_20_pages():
    class Pages:
        def __init__(self):
            self.calls = []

        def get(self, url, **kw):
            self.calls.append(url)
            n = len(self.calls)
            return Resp(doc={"value": [{"id": n}], "nextLink": f"{signin.ARM}/x?page={n + 1}"})

    s = Pages()
    with pytest.raises(prov.ProviderError, match="more than 20 pages"):
        signin._arm(s, "tok", "/x", limit=1000)
    assert len(s.calls) == 20


@pytest.mark.parametrize("resp, words", [
    (Resp(status=401), "Reader on the subscription"),
    (Resp(status=500), "Azure answered 500"),
    (Resp(doc=ValueError("not json")), "wasn't JSON"),
])
def test_arm_refusals_say_what_to_do(resp, words):
    with pytest.raises(prov.ProviderError, match=words):
        signin._arm(Session([("https", resp)]), "tok", "/x")


def test_an_unreachable_arm_names_the_error_kind_only():
    with pytest.raises(prov.ProviderError, match=r"Couldn't reach Azure \(ConnectionError\)"):
        signin._arm(Session([]), "tok", "/x")


def test_azure_asks_at_most_20_subscriptions():
    subs = [{"subscriptionId": f"{i:08d}-2222-3333-4444-555555555555"} for i in range(25)]
    s = Session([(f"{signin.ARM}/subscriptions?", Resp(doc={"value": subs})),
                 (f"{signin.ARM}/subscriptions/", Resp(doc={"value": []}))])
    assert signin.azure_deployments(s, "tok") == []
    assert len(s.calls) == 1 + 20


def test_azure_stops_once_50_deployments_are_found():
    acct = f"/subscriptions/{SUB}/resourceGroups/rg/providers/Microsoft.CognitiveServices/accounts"
    accounts = [{"kind": "OpenAI", "name": f"a{i}", "id": f"{acct}/a{i}",
                 "properties": {"endpoint": f"https://a{i}.openai.azure.com"}} for i in (1, 2, 3)]
    deps = Resp(doc={"value": [{"name": f"d{j}", "properties": {"model": {"name": "gpt-5.1"}}} for j in range(25)]})
    s = Session([(f"{signin.ARM}/subscriptions?", Resp(doc={"value": [{"subscriptionId": SUB}]})),
                 (f"{signin.ARM}/subscriptions/{SUB}/providers/", Resp(doc={"value": accounts})),
                 (f"{signin.ARM}{acct}/", deps)])
    got = signin.azure_deployments(s, "tok")
    assert len(got) == 50 and {g["resource"] for g in got} == {"a1", "a2"}
    assert sum("/deployments?" in url for url, _ in s.calls) == 2
