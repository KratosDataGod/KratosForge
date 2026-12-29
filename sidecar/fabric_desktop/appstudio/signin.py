"""AI provider tiles for App Studio (WR-776): click a provider, sign in inside KratosForge, and KratosForge
keeps what it needs. Nothing to type into a form.

How each tile signs in:

``key``     The provider's own key page opens in a KratosForge window (the shell pins that window to the
            provider's hosts and its sign-in hosts). The person signs in there, makes a key and clicks the
            page's Copy. While that window is open the engine watches the clipboard for that provider's key
            and nothing else: only a text that is wholly the provider's key shape is looked at, it is checked
            by listing the provider's models (no tokens spent), and only a key the provider accepts is saved,
            to Windows Credential Manager under ``KratosForge/appstudio-<tile>``. The clipboard is then
            cleared if it still holds the key. No script runs in the provider's page and its content is never
            read. A tile whose key shape is too plain to recognize safely (Mistral) waits for the person's
            "Use the key I copied" instead of watching.
``entra``   Microsoft's models through Azure OpenAI / Azure AI Foundry, with the Microsoft account the person
            already signed in to KratosForge with. No key: a token for Azure AI is asked for each request.
``local``   Models on this PC (Ollama). Found by asking localhost; no sign-in.

After saving, only the provider and the key's last four characters are shown, so a key copied by mistake is
visible. Windows clipboard history (Win+V, and its cloud sync when on) may still hold the key; the screen says
so. The key is never returned, logged, audited or put in an error; connections keep only the reference.
"""

from __future__ import annotations

import re
import secrets
import sys
import threading
import time
from typing import Any, Callable
from urllib.parse import quote

from .. import paging
from . import providers as prov

WATCH_SECONDS = 600  # a sign-in window left open this long stops being watched
MAX_TEXT = 512  # clipboard text longer than this is never a key, so it isn't looked at

# Each tile: the provider it makes connections for, how it signs in, the page the shell opens, the hosts
# that window may visit (the shell keeps its own copy of these, app/src-tauri/src/ai_signin.rs), the key
# shape the clipboard must wholly match, and the models offered first.
TILES: dict[str, dict[str, Any]] = {
    "claude": {"label": "Claude", "provider": "anthropic", "kind": "key", "watch": True,
               "page": "https://console.anthropic.com/settings/keys",
               "shape": re.compile(r"sk-ant-api\d\d-[A-Za-z0-9_\-]{80,200}"),
               "suggested": ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"],
               "note": "Anthropic doesn't let other apps sign in with a Claude subscription, so KratosForge uses a "
                       "Console key, billed by Anthropic."},
    "chatgpt": {"label": "ChatGPT", "provider": "openai", "kind": "key", "watch": True,
                "page": "https://platform.openai.com/api-keys",
                "shape": re.compile(r"sk-(?:proj|svcacct)-[A-Za-z0-9_\-]{40,300}"),
                "suggested": ["gpt-5.1", "gpt-5.1-mini"],
                "note": "Uses an OpenAI platform key, billed by OpenAI. Signing in with a ChatGPT plan comes once "
                        "OpenAI admits KratosForge to its Sign in with ChatGPT program."},
    "copilot": {"label": "Microsoft Copilot models", "provider": "azure-openai", "kind": "entra", "watch": False,
                "page": "", "shape": None, "suggested": [],
                "note": "Uses your Microsoft sign-in and a model your organization deployed in Azure AI Foundry. "
                        "Needs the Cognitive Services OpenAI User role on that resource."},
    "gemini": {"label": "Gemini", "provider": "gemini", "kind": "key", "watch": True,
               "page": "https://aistudio.google.com/apikey",
               "shape": re.compile(r"AIza[0-9A-Za-z_\-]{35}"),
               "suggested": ["gemini-2.5-pro", "gemini-2.5-flash"],
               "note": "Uses a Google AI Studio key, billed by Google."},
    "mistral": {"label": "Mistral", "provider": "mistral", "kind": "key", "watch": False,
                "page": "https://console.mistral.ai/api-keys",
                "shape": re.compile(r"[A-Za-z0-9]{32}"),
                "suggested": ["mistral-large-latest", "mistral-medium-latest"],
                "note": "Uses a Mistral console key, billed by Mistral."},
    "local": {"label": "On this PC", "provider": "ollama", "kind": "local", "watch": False,
              "page": "", "shape": None, "suggested": [],
              "note": "Models running on this PC. Nothing leaves the PC."},
}
CRED_PREFIX = "KratosForge/appstudio-"


def key_ref(tile: str) -> str:
    return f"credman:{CRED_PREFIX}{tile}"


def matches(tile: str, text: Any) -> bool:
    """Whether ``text`` is wholly ``tile``'s key shape (surrounding white space allowed)."""
    shape = TILES.get(tile, {}).get("shape")
    if shape is None or not isinstance(text, str) or len(text) > MAX_TEXT:
        return False
    return bool(shape.fullmatch(text.strip()))


# ---------------------------------------------------------------- clipboard (Windows)


class Clipboard:
    """The Windows clipboard, read only when its sequence number changes. Off Windows there is none."""

    def sequence(self) -> int:
        if sys.platform != "win32":
            return 0
        import ctypes
        return int(ctypes.windll.user32.GetClipboardSequenceNumber())

    def text(self) -> str:
        if sys.platform != "win32":
            return ""
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        user32.GetClipboardData.restype = wintypes.HANDLE
        kernel32.GlobalLock.argtypes, kernel32.GlobalLock.restype = [wintypes.HGLOBAL], ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        kernel32.GlobalSize.argtypes, kernel32.GlobalSize.restype = [wintypes.HGLOBAL], ctypes.c_size_t
        cf_unicodetext = 13
        if not user32.IsClipboardFormatAvailable(cf_unicodetext) or not user32.OpenClipboard(None):
            return ""
        try:
            handle = user32.GetClipboardData(cf_unicodetext)
            if not handle or kernel32.GlobalSize(handle) > (MAX_TEXT + 1) * 2:
                return ""  # too long to be a key: not copied out at all
            ptr = kernel32.GlobalLock(handle)
            if not ptr:
                return ""
            try:
                return ctypes.wstring_at(ptr)[:MAX_TEXT + 1]
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()

    def clear(self) -> None:
        if sys.platform != "win32":
            return
        import ctypes
        user32 = ctypes.windll.user32
        if user32.OpenClipboard(None):
            try:
                user32.EmptyClipboard()
            finally:
                user32.CloseClipboard()


# ---------------------------------------------------------------- key watch


class KeyWatches:
    """Open sign-in windows and what each has found. ``validate(tile, key)`` lists the provider's models
    with the key (raises ProviderError when refused); ``write(target, key)`` saves it to Credential Manager."""

    def __init__(self, validate: Callable[[str, str], list[str]], write: Callable[[str, str], None],
                 clipboard: Clipboard | None = None, clock: Callable[[], float] = time.monotonic):
        self._validate, self._write = validate, write
        self.clipboard = clipboard or Clipboard()
        self._clock = clock
        self._lock = threading.Lock()
        self._open: dict[str, dict[str, Any]] = {}

    def start(self, tile: str) -> dict[str, Any]:
        info = TILES.get(tile)
        if not info or info["kind"] != "key":
            raise prov.ProviderError("That AI doesn't sign in with a key page.")
        watch_id = secrets.token_hex(8)
        with self._lock:
            # One window per tile: a second click replaces the first.
            self._open = {k: v for k, v in self._open.items() if v["tile"] != tile}
            self._open[watch_id] = {"tile": tile, "seq": self.clipboard.sequence(), "at": self._clock(),
                                    "state": "watching", "models": [], "message": ""}
        return {"watch_id": watch_id, "tile": tile, "page": info["page"], "watch": info["watch"], "state": "watching"}

    def stop(self, watch_id: str) -> dict[str, Any]:
        with self._lock:
            self._open.pop(watch_id, None)
        return {"watch_id": watch_id, "state": "stopped"}

    def poll(self, watch_id: str, use_copied: bool = False) -> dict[str, Any]:
        """What the window has found: ``watching``, ``saved`` (with the models the key can use),
        ``refused`` (the provider refused the key; still watching for another), or ``expired``."""
        with self._lock:
            watch = self._open.get(watch_id)
            if watch is None:
                return {"watch_id": watch_id, "state": "expired", "message": "That sign-in window was closed. Click the tile again."}
            if watch["state"] == "saved":
                return self._public(watch_id, watch)
            if self._clock() - watch["at"] > WATCH_SECONDS:
                self._open.pop(watch_id, None)
                return {"watch_id": watch_id, "state": "expired", "message": "The sign-in window waited 10 minutes. Click the tile again."}
            tile = watch["tile"]
            seq = self.clipboard.sequence()
            if not use_copied and (not TILES[tile]["watch"] or seq == watch["seq"]):
                return self._public(watch_id, watch)
            watch["seq"] = seq
        read_at = self.clipboard.sequence()  # before the text: anything copied after it is newer
        text = self.clipboard.text()
        if not matches(tile, text):
            if use_copied:
                return self._set(watch_id, "watching", f"What's copied isn't a {TILES[tile]['label']} key. "
                                 "Click Copy next to the new key on the page, then try again.")
            return self._public(watch_id, watch)
        key = text.strip()
        try:
            models = self._validate(tile, key)
        except prov.ProviderError:
            return self._set(watch_id, "refused", f"{TILES[tile]['label']} didn't accept that key. Copy the new key from the page again.")
        try:
            self._write(f"{CRED_PREFIX}{tile}", key)
        except Exception as exc:  # noqa: BLE001 - credman's messages name the credential, never the key
            return self._set(watch_id, "refused", str(exc).replace(key, "[removed]"))
        # Cleared only when nothing was copied since the key was read, so nothing newer is lost.
        if self.clipboard.sequence() == read_at:
            self.clipboard.clear()
        return self._set(watch_id, "saved", "", models, hint=key[-4:])

    def _set(self, watch_id: str, state: str, message: str, models: list[str] | None = None, hint: str = "") -> dict[str, Any]:
        with self._lock:
            watch = self._open.get(watch_id)
            if watch is None:
                return {"watch_id": watch_id, "state": "expired", "message": "That sign-in window was closed. Click the tile again."}
            watch.update(state=state, message=message, models=models or watch["models"], hint=hint or watch.get("hint", ""))
            return self._public(watch_id, watch)

    @staticmethod
    def _public(watch_id: str, watch: dict[str, Any]) -> dict[str, Any]:
        return {"watch_id": watch_id, "tile": watch["tile"], "state": watch["state"], "message": watch["message"],
                "models": list(watch["models"]), "hint": watch.get("hint", "")}


def pick_models(tile: str, seen: list[str]) -> list[str]:
    """The models to offer: the tile's suggestions the key can use first, then the rest it saw."""
    suggested = [m for m in TILES[tile]["suggested"] if m in seen]
    return suggested + [m for m in seen if m not in suggested]


# ---------------------------------------------------------------- this PC

LOCAL = "http://127.0.0.1:11434"  # the address literally, so no name lookup can send it elsewhere


def local_models(session: Any) -> list[str]:
    """Models Ollama serves on this PC, or [] when it isn't running. Only localhost is asked."""
    try:
        resp = session.get(f"{LOCAL}/api/tags", timeout=(1, 2), allow_redirects=False)
        if resp.status_code != 200 or len(resp.content) > 1_000_000:
            return []
        doc = resp.json()
    except Exception:  # noqa: BLE001  # silent-ok: not running, or not Ollama, so there are no local models
        return []
    models = doc.get("models") if isinstance(doc, dict) else None
    names = [m.get("name") for m in models or [] if isinstance(m, dict)]
    return [n for n in names if isinstance(n, str) and prov._MODEL.fullmatch(n)][:50]


# ---------------------------------------------------------------- Azure AI (Microsoft models)

ARM = "https://management.azure.com"
ARM_SCOPES = ["https://management.azure.com/user_impersonation"]
AI_SCOPES = ["https://cognitiveservices.azure.com/.default"]
MAX_SUBSCRIPTIONS = 20
MAX_RESOURCES = 50


def _arm(session: Any, token: str, path: str, limit: int = MAX_RESOURCES) -> list[dict[str, Any]]:
    """One Azure Resource Manager list, following its nextLink pages (only on management.azure.com) until
    ``limit`` entries are in hand."""
    out: list[dict[str, Any]] = []
    url = f"{ARM}{path}"
    pages = paging.Pages("Azure resources", max_pages=20, start=url)
    while True:
        try:
            resp = session.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=prov.TIMEOUT,
                               allow_redirects=False)
        except Exception as exc:  # noqa: BLE001 - the token is in a header, never in the message
            raise prov.ProviderError(f"Couldn't reach Azure ({type(exc).__name__}). Check your connection, then try again.") from None
        if resp.status_code in (401, 403):
            raise prov.ProviderError("Azure refused the request. Your account needs Reader on the subscription that holds the model.")
        if resp.status_code != 200:
            raise prov.ProviderError(f"Azure answered {resp.status_code}. Try again, or ask your Azure admin.")
        try:
            doc = resp.json()
            value, nxt = doc.get("value"), doc.get("nextLink")
        except Exception:  # noqa: BLE001 - any unreadable reply reads the same to the person
            raise prov.ProviderError("Azure's reply wasn't JSON. Try again, or ask your Azure admin.") from None
        out += [v for v in value or [] if isinstance(v, dict)]
        if len(out) >= limit or not isinstance(nxt, str) or not nxt.startswith(f"{ARM}/"):
            return out[:limit]
        try:
            url = pages.follow(nxt)
        except paging.PagingError as exc:
            raise prov.ProviderError(str(exc)) from None


def azure_deployments(session: Any, token: str) -> list[dict[str, Any]]:
    """The Azure OpenAI and AI Foundry model deployments this account can see: endpoint, deployment, model."""
    out: list[dict[str, Any]] = []
    subs = _arm(session, token, "/subscriptions?api-version=2022-12-01", MAX_SUBSCRIPTIONS)
    for sub in subs:
        sub_id = str(sub.get("subscriptionId") or "")
        if not re.fullmatch(r"[0-9a-fA-F\-]{36}", sub_id):
            continue
        accounts = _arm(session, token, f"/subscriptions/{sub_id}/providers/Microsoft.CognitiveServices/accounts?api-version=2023-05-01")
        for acct in accounts[:MAX_RESOURCES]:
            if acct.get("kind") not in ("OpenAI", "AIServices"):
                continue
            endpoint = str((acct.get("properties") or {}).get("endpoint") or "").rstrip("/")
            acct_id = str(acct.get("id") or "")
            if prov.endpoint_problem("azure-openai", endpoint) or not acct_id.startswith(f"/subscriptions/{sub_id}/"):
                continue
            for dep in _arm(session, token, f"{quote(acct_id)}/deployments?api-version=2023-05-01")[:MAX_RESOURCES]:
                name = str(dep.get("name") or "")
                model = str(((dep.get("properties") or {}).get("model") or {}).get("name") or "")
                if prov._DEPLOYMENT.fullmatch(name):
                    out.append({"resource": str(acct.get("name") or ""), "endpoint": endpoint, "deployment": name,
                                "model": model if prov._MODEL.fullmatch(model or "-") else name})
            if len(out) >= MAX_RESOURCES:
                return out[:MAX_RESOURCES]
    return out
