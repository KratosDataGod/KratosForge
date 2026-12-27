"""A real PC side for mobile/test/client.test.mjs: the companion service, its listener and a relay
with the PC's link to it, all on 127.0.0.1, with a fake engine whose feed has one cancellable SQL run.

Prints one JSON line: the QR code's text and the relay route. Allows every phone that pairs, with
Monitor and run allowed items. Then reads commands on stdin: "remove" revokes every phone. Ends when
stdin closes. Test helper only: it writes to a temporary folder and nothing else."""

import asyncio
import contextlib
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

from fabric_desktop.companion import listener as lst
from fabric_desktop.companion import noise, pairing
from fabric_desktop.companion import relay as R
from fabric_desktop.companion.feed import RunFeed, run
from fabric_desktop.companion.netprofile import Address
from fabric_desktop.companion.relay_link import RelayLink
from fabric_desktop.companion.service import CompanionService
from fabric_desktop.integrations.store import COMPANION, IntegrationStore


class FakeService:
    def __init__(self) -> None:
        self.cancelled: list[str] = []
        self._companion_feed = RunFeed(self, sources={
            "sql_runs": lambda s, now: [run("sql", "ex_1", "SQL query on sales", "cancelled" if s.cancelled else "running",
                                            can_cancel=True, now=now)]})

    def sql_cancel(self, native: str) -> dict:
        self.cancelled.append(native)
        return {}


def out(value: dict) -> None:
    sys.stdout.write(json.dumps(value) + "\n")
    sys.stdout.flush()


def main() -> None:
    folder = Path(tempfile.mkdtemp(prefix="kf-companion-"))
    lst.PER_IP = 1000
    store = IntegrationStore(folder / "i.sqlite")
    companion = CompanionService(FakeService(), store, (noise.KeyPair.generate(), b"\x02" * 32), lambda: True,
                                 audit=lambda *a, **k: None)
    li = lst.Listener(companion.handle, lambda: [Address("127.0.0.1", "lo", "Private")], allow_loopback=True)
    li.start()

    relay, loop, ready, port = R.Relay(), asyncio.new_event_loop(), threading.Event(), [0]

    def serve() -> None:
        async def go() -> None:
            server = await relay.serve("127.0.0.1", 0)
            port[0] = server.sockets[0].getsockname()[1]
            ready.set()
            await asyncio.Event().wait()
        with contextlib.suppress(RuntimeError):
            loop.run_until_complete(go())

    threading.Thread(target=serve, daemon=True).start()
    ready.wait(5)

    def phones() -> list[bytes]:
        return [pairing.unb64(c["device_keys"]["monitor"], 65) for c in store.clients() if c["kind"] == COMPANION]

    link = RelayLink(companion.handle, companion.relay_key, "127.0.0.1", port[0], phones)
    link.start()
    relay_route = f"relay://127.0.0.1:{port[0]}/{link.routing_id}"
    req = companion.pair([f"127.0.0.1:{li.port}", relay_route])
    out({"qr": req["qr"], "relay": relay_route, "lan": f"127.0.0.1:{li.port}"})

    def approve() -> None:
        end = time.monotonic() + 30
        while time.monotonic() < end:
            for w in companion.pairings.waiting():
                companion.decide(w["id"], True, "monitor_and_run")
                return
            time.sleep(0.05)

    threading.Thread(target=approve, daemon=True).start()
    for line in sys.stdin:
        if line.strip() == "remove":
            for c in companion.phones():
                store.revoke_client(c["id"])
                companion.drop(c["id"])
            out({"removed": True})
    link.stop()
    li.stop()


if __name__ == "__main__":
    main()
