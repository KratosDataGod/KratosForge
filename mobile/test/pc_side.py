"""The PC's side of a real pairing and one signed command, for mobile/test/interop.test.mjs.

Speaks hex lines on stdin and stdout. Test helper only: it never opens a socket or a file."""

import json
import sys
import time

from fabric_desktop.companion import channel, noise, pairing


def out(value: str) -> None:
    sys.stdout.write(value + "\n")
    sys.stdout.flush()


def main() -> None:
    p = pairing.Pairings(noise.KeyPair.generate())
    req = p.new(["127.0.0.1:1"])
    out(req["qr"])
    out(p.first(req["id"], bytes.fromhex(sys.stdin.readline().strip())).hex())
    out(p.third(req["id"], bytes.fromhex(sys.stdin.readline().strip())))
    device = p.decide(req["id"], True, "monitor_and_run")
    session = p.session(req["id"])
    assert device is not None and session is not None
    client = {"id": "cp_test", "name": device["name"],
              "device_keys": {"monitor": pairing.b64(device["monitor_key"]),
                              "operational": pairing.b64(device["operational_key"])}}
    c = channel.CompanionChannel(None, None, client, session.handshake_hash, "companion-lan", channel.Commands())  # type: ignore[arg-type]
    request = json.loads(session.decrypt(bytes.fromhex(sys.stdin.readline().strip())))
    target = request["args"].get("id", "")
    ok = c._signed(request["sig"], channel.statement(session.handshake_hash, request["request_id"], request["call"], target))
    out(session.encrypt(json.dumps({"n": request["n"], "verified": ok, "name": device["name"],
                                    "at": int(time.time())}).encode()).hex())


if __name__ == "__main__":
    main()
