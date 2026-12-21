"""App Studio > AI connections (Preview, WR-776): the provider tiles and their in-app sign-in.

Clicking a tile starts its sign-in (appstudio/signin.py): a key tile's page opens in a KratosForge window
the shell keeps to that provider's hosts, and these methods watch for the key the person copies there,
check it with the provider, and keep it in Windows Credential Manager. The Microsoft tile uses the
person's KratosForge sign-in and lists the Azure OpenAI deployments they can see; the PC tile asks
Ollama on this PC. Then the person picks a model and KratosForge saves an ordinary App Studio connection
that names the key by reference only.

No method here returns, logs or audits a key: a saved key comes back as its last four characters.
Prompts go to a provider only after the person picks it and agrees, as for every App Studio connection.
"""

from __future__ import annotations

import threading
from typing import Any

from . import credman, http_session
from .appstudio import policy as as_policy
from .appstudio import providers as prov
from .appstudio import signin

METHODS = {"appstudio_ai_tiles", "appstudio_ai_key_watch", "appstudio_ai_azure_deployments", "appstudio_ai_connect"}
_WATCHES_LOCK = threading.Lock()


class AppStudioAIMixin:
    # ---------------------------------------------------------------- helpers

    def _ai_watches(self) -> signin.KeyWatches:
        with _WATCHES_LOCK:
            if getattr(self, "_appstudio_ai_watches", None) is None:
                self._appstudio_ai_watches = signin.KeyWatches(self._ai_check_key, lambda target, key: credman.write(target, "KratosForge", key))
            return self._appstudio_ai_watches

    def _ai_check_key(self, tile: str, key: str) -> list[str]:
        """The models ``key`` can use at ``tile``'s provider, at the provider's own address only."""
        info = signin.TILES[tile]
        conn = {"name": f"{info['label']} check", "provider": info["provider"], "model": "check",
                "key_ref": signin.key_ref(tile)}
        got = prov.validate(conn, http_session.session(), key_reader=lambda _ref: key)
        return signin.pick_models(tile, got["models"])

    # ---------------------------------------------------------------- methods

    def appstudio_ai_tiles(self) -> dict[str, Any]:
        """The provider tiles: how each signs in, whether the organization allows it, whether a key is
        already kept (its last four characters only) and, for this PC, the models Ollama serves."""
        pol = as_policy.current()
        conns = self._appstudio_store().list()["connections"]  # type: ignore[attr-defined]
        tiles = []
        for tile_id, info in signin.TILES.items():
            hint = ""
            if info["kind"] == "key":
                try:
                    kept = credman.read(f"{signin.CRED_PREFIX}{tile_id}")
                except credman.CredentialError:
                    kept = None
                hint = kept[-4:] if kept else ""
            connected = [c["id"] for c in conns if c["provider"] == info["provider"]
                         and (info["kind"] != "key" or c.get("key_ref") == signin.key_ref(tile_id))]
            tiles.append({"id": tile_id, "label": info["label"], "provider": info["provider"], "kind": info["kind"],
                          "page": info["page"], "watch": info["watch"], "note": info["note"],
                          "allowed": pol["enabled"] and (pol["providers"] is None or info["provider"] in pol["providers"]),
                          "key_hint": hint, "connections": connected, "suggested": list(info["suggested"]),
                          "models": signin.local_models(http_session.session()) if info["kind"] == "local" else []})
        return {"tiles": tiles, "clipboard_note": "Windows clipboard history (Win+V) may still hold a copied key. "
                "Clear it there if you use clipboard history."}

    def appstudio_ai_key_watch(self, tile: str = "", watch_id: str = "", use_copied: bool = False, stop: bool = False) -> dict[str, Any]:
        """A key tile's sign-in: with ``tile``, start watching for its key while its window is open; with
        ``watch_id``, what was found (``use_copied`` checks the clipboard now, for tiles that don't watch);
        ``stop`` when the window closes."""
        watches = self._ai_watches()
        if stop:
            return watches.stop(str(watch_id))
        if watch_id:
            return watches.poll(str(watch_id), use_copied=bool(use_copied))
        tile = str(tile)
        info = signin.TILES.get(tile)
        if info is None or info["kind"] != "key":
            raise ValueError("Choose one of the AI tiles that signs in with a key page.")
        as_policy.check({"provider": info["provider"], "endpoint": prov.PROVIDERS[info["provider"]]["endpoint"] or ""})
        return watches.start(tile)

    def appstudio_ai_azure_deployments(self) -> dict[str, Any]:
        """The Azure OpenAI and AI Foundry deployments the signed-in account can see. Reads Azure only."""
        from .auth import SignInRequired
        try:
            token = self.auth._token(signin.ARM_SCOPES)  # type: ignore[attr-defined]
        except SignInRequired:
            raise prov.ProviderError("Sign in to KratosForge with your Microsoft account first.") from None
        found = signin.azure_deployments(http_session.session(), token)
        self._appstudio_ai_azure = {(d["endpoint"], d["deployment"]) for d in found}
        return {"deployments": found}

    def appstudio_ai_connect(self, tile: str, model: str, endpoint: str = "", deployment: str = "",
                             make_default: bool = True) -> dict[str, Any]:
        """Save the connection a tile's sign-in made: the provider, the model the person picked, and the key
        by reference. Prompts are sent only after the person agrees, per connection, as before."""
        info = signin.TILES.get(str(tile))
        if info is None:
            raise ValueError("Choose one of the AI tiles.")
        conn: dict[str, Any] = {"name": info["label"], "provider": info["provider"], "model": str(model)}
        if info["kind"] == "key":
            conn["key_ref"] = signin.key_ref(str(tile))
        elif info["kind"] == "entra":
            if (str(endpoint), str(deployment)) not in getattr(self, "_appstudio_ai_azure", set()):
                raise ValueError("Pick one of the deployments Azure listed for your account.")
            conn.update(endpoint=str(endpoint), deployment=str(deployment), key_ref=prov.ENTRA,
                        name=f"{info['label']} ({deployment})")
        store = self._appstudio_store()  # type: ignore[attr-defined]
        for existing in store.list()["connections"]:
            if existing["name"] == conn["name"] and existing["provider"] == conn["provider"]:
                conn["id"] = existing["id"]
                conn["consent"], conn["limits"] = existing["consent"], existing["limits"]
        if info["kind"] == "entra":  # the generic save refuses the Microsoft sign-in: the deployment was checked above
            saved = self._appstudio_save_connection(prov.normalize(conn), make_default)  # type: ignore[attr-defined]
        else:
            saved = self.appstudio_connection_save(conn, make_default=make_default)  # type: ignore[attr-defined]
        test = prov.validate(saved, http_session.session(), key_reader=self._ai_key)  # type: ignore[attr-defined]
        return {"connection": saved, "test": test}
