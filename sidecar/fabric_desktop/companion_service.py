"""What the app's Settings > Mobile companion page calls (MC-006; engine RPC methods, see server.py).

Proof of concept. The page and every method here exist only while the developer flag is set:
the environment variable KRATOSFORGE_COMPANION_POC=1 when the engine starts. Without it,
companion_status answers {"available": false}, the page stays hidden and every other method
refuses. Nothing sets the flag: a release build never has it unless a developer sets it by hand.

"Let phones connect to this PC" is held in memory only, so it is off at every engine start.
Turning it on starts the listener (companion/listener.py) on this PC's private network addresses
and, when KRATOSFORGE_COMPANION_RELAY=host:port is set too, the link to a relay the person runs
on their own network (companion/relay_link.py). Turning it off, or Disconnect all phones, stops
both and ends every phone's connection; paired phones stay paired.

None of these is a capability: a phone or an external tool can't call them. The pairing code's
text goes to the page to be drawn and nowhere else: it isn't logged, saved or put in a support
bundle.
"""

from __future__ import annotations

import os
import threading
from typing import Any

from .companion import netprofile, pairing
from .companion.allowlist import AllowList, NotAllowed
from .companion.listener import Listener
from .companion.service import GRANTS, CompanionService, load_keys

METHODS = {"companion_status", "companion_set_on", "companion_pair", "companion_cancel_pair", "companion_decide",
           "companion_remove", "companion_disconnect_all", "companion_allow"}

FLAG = "KRATOSFORGE_COMPANION_POC"
RELAY = "KRATOSFORGE_COMPANION_RELAY"
PHONE_KINDS = ("notebook", "pipeline")


def available() -> bool:
    return os.environ.get(FLAG) == "1"


def relay_address() -> tuple[str, int] | None:
    raw = os.environ.get(RELAY, "").strip()
    host, _, port = raw.rpartition(":")
    host = host.strip("[]")
    if not host or not port.isdigit() or not 0 < int(port) < 65536:
        return None
    return host, int(port)


def _address(ip: str, port: int) -> str:
    return f"[{ip}]:{port}" if ":" in ip else f"{ip}:{port}"


class CompanionMixin:
    root: Any  # from Service
    integration_store: Any  # IntegrationsMixin
    pc_schedules: Any  # ScheduleMixin

    # ---- the parts, made on first use

    def _companion_state(self) -> dict[str, Any]:
        state = getattr(self, "_companion", None)
        if state is None:
            state = self._companion = {"on": False, "service": None, "keys_problem": "", "listener": None, "link": None,
                                       "lock": threading.Lock()}
        return state

    def _companion_on(self) -> bool:
        return available() and bool(self._companion_state()["on"])

    def _companion_service(self) -> CompanionService:
        if not available():
            raise PermissionError("The mobile companion is a developer preview and isn't turned on in this build.")
        state = self._companion_state()
        with state["lock"]:
            if state["service"] is None:
                keys = load_keys(self.root)
                if keys is None:
                    raise PermissionError("This PC can't keep the companion's keys safely (they need Windows "
                                          "data protection for this account), so phones can't pair.")
                state["service"] = CompanionService(self, self.integration_store, keys, self._companion_on)
            return state["service"]

    def _companion_phone_keys(self) -> list[bytes]:
        return [pairing.unb64(c["device_keys"]["monitor"], 65) for c in self._companion_service().phones()
                if isinstance(c.get("device_keys"), dict)]

    def _companion_start(self) -> None:
        companion = self._companion_service()
        state = self._companion_state()
        if state["listener"] is None:
            listener = Listener(companion.handle, netprofile.snapshot)
            listener.start()
            state["listener"] = listener
        if state["link"] is None and (relay := relay_address()) is not None:
            from .companion.relay_link import RelayLink
            link = RelayLink(companion.handle, companion.relay_key, relay[0], relay[1], self._companion_phone_keys,
                             enabled=self._companion_on)
            link.start()
            state["link"] = link

    def _companion_stop(self) -> None:
        state = self._companion_state()
        state["on"] = False
        listener, link = state["listener"], state["link"]
        state["listener"] = state["link"] = None
        if state["service"] is not None:
            state["service"].drop()
        if listener is not None:
            listener.stop()
        if link is not None:
            link.stop()

    def companion_shutdown(self) -> None:
        """The engine is stopping."""
        if getattr(self, "_companion", None) is not None:
            self._companion_stop()

    # ---- what the page shows

    def _companion_schedules(self) -> list[dict[str, Any]]:
        allowed = {e["id"]: e for e in AllowList(self).runnable()}
        rows = []
        for s in self.pc_schedules.listing():
            kind = (s.get("target") or {}).get("kind")
            if kind not in PHONE_KINDS:
                continue
            entry = allowed.get(s["id"])
            rows.append({"id": s["id"], "label": s.get("label", ""), "kind": kind,
                         "allowed": entry is not None, "state": entry["state"] if entry else ""})
        return sorted(rows, key=lambda r: str(r["label"]).lower())

    def companion_status(self) -> dict[str, Any]:
        if not available():
            return {"available": False}
        try:
            companion = self._companion_service()
        except PermissionError as exc:
            return {"available": True, "ready": False, "problem": str(exc), "on": False}
        state = self._companion_state()
        listener, link = state["listener"], state["link"]
        live = companion.connected()
        phones = [{"id": c["id"], "name": c["name"], "platform": (c.get("device_keys") or {}).get("platform", "unknown"),
                   "paired_at": c["created_at"], "expires_at": c["expires_at"], "last_used_at": c.get("last_used_at"),
                   "grant": "monitor_and_run" if "RUN_SAVED_ITEMS" in c["grants"] else "monitor",
                   "connected": c["id"] in live} for c in companion.phones()]
        try:
            schedules, schedules_problem = self._companion_schedules(), ""
        except (OSError, ValueError) as exc:
            schedules, schedules_problem = [], f"Couldn't read this PC's schedules: {exc}"
        relay = relay_address()
        return {"available": True, "ready": True, "on": self._companion_on(),
                "listening": listener.bound if listener else [], "port": listener.port if listener else None,
                "relay": {"set": relay is not None, "connected": bool(link and link.connected)},
                "phones": phones, "waiting": companion.pairings.waiting(),
                "schedules": schedules, "schedules_problem": schedules_problem}

    # ---- what the person does there

    def companion_set_on(self, on: bool) -> dict[str, Any]:
        self._companion_service()
        state = self._companion_state()
        if on:
            state["on"] = True
            try:
                self._companion_start()
            except Exception:
                self._companion_stop()
                raise
        else:
            self._companion_stop()
        return self.companion_status()

    def companion_pair(self) -> dict[str, Any]:
        """A new pairing request and the text for its QR code, for the page to draw. Never logged."""
        companion = self._companion_service()
        state = self._companion_state()
        listener = state["listener"]
        if not self._companion_on() or listener is None:
            raise PermissionError("Turn on Let phones connect to this PC first.")
        addresses = [_address(ip, listener.port) for ip in listener.bound]
        if (relay := relay_address()) is not None and state["link"] is not None:
            addresses.append(f"relay://{_address(relay[0], relay[1])}/{state['link'].routing_id}")
        if not addresses:
            raise PermissionError("This PC isn't on a private network a phone can reach. Phones connect only over a "
                                  "network Windows calls Private or Domain, or through a relay you run.")
        try:
            req = companion.pair(addresses)
        except pairing.PairingError as exc:
            raise PermissionError(str(exc)) from None
        return {"id": req["id"], "qr": req["qr"], "expires_in": req["expires_in"]}

    def companion_cancel_pair(self, request_id: str) -> dict[str, Any]:
        self._companion_service().pairings.cancel(str(request_id))
        return self.companion_status()

    def companion_decide(self, request_id: str, approve: bool, grant: str = "monitor") -> dict[str, Any]:
        if grant not in GRANTS:
            raise ValueError(f"grant should be one of {', '.join(GRANTS)}")
        try:
            self._companion_service().decide(str(request_id), bool(approve), grant)
        except pairing.PairingError as exc:
            raise ValueError(str(exc)) from None
        return self.companion_status()

    def companion_remove(self, device_id: str) -> dict[str, Any]:
        companion = self._companion_service()
        client = self.integration_store.client(str(device_id))
        if client is None or client["kind"] != "companion" or client["revoked_at"]:
            raise ValueError("That phone isn't paired with this PC.")
        self.integration_store.revoke_client(client["id"])
        companion.drop(client["id"])
        return self.companion_status()

    def companion_disconnect_all(self) -> dict[str, Any]:
        """Emergency stop: every phone loses its connection now, and phones can't connect until the
        person turns it back on. They stay paired."""
        self._companion_service()
        self._companion_stop()
        return self.companion_status()

    def companion_allow(self, schedule_id: str, allowed: bool) -> dict[str, Any]:
        self._companion_service()
        schedule_id = str(schedule_id)
        if allowed:
            schedule = self.pc_schedules.get(schedule_id)
            if (schedule.get("target") or {}).get("kind") not in PHONE_KINDS:
                raise ValueError("Only notebook and pipeline schedules can be run from a phone.")
            try:
                AllowList(self).allow(schedule_id)
            except NotAllowed as exc:
                raise ValueError(str(exc)) from None
        else:
            AllowList(self).disallow(schedule_id)
        return self.companion_status()
