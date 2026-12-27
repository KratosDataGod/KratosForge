"""The PC and the phone agree byte for byte (MC-007): the same inputs give the same prologue,
pairing code and command statement on both sides, and the phone's signatures (made by
mobile/src/protocol.ts, saved in tests/fixtures/companion_golden.json) verify with the PC's code.
mobile/test/protocol.test.mjs checks the same file from the phone's side."""

from __future__ import annotations

import json
import time
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from fabric_desktop.companion import channel, noise, pairing

G = json.loads((Path(__file__).parent / "fixtures" / "companion_golden.json").read_text(encoding="utf-8"))
HH = bytes.fromhex(G["handshake_hash"])
PC = bytes.fromhex(G["pc_public"])


def test_the_pcs_bytes_are_still_the_golden_ones() -> None:
    assert pairing.prologue(G["request_id"], PC).hex() == G["prologue"]
    assert pairing.code(HH) == G["code"]
    assert pairing.device_statement(PC, G["request_id"]).hex() == G["device_statement"]
    c = G["command"]
    assert channel.statement(HH, c["request_id"], c["call"], c["target"], c["preset"]).hex() == c["statement"]
    from fabric_desktop.companion.service import _framed
    assert _framed(bytes.fromhex(G["first_message"])) == (b"K", "cp_0123456789", bytes(range(3)))
    assert G["reconnect_prologue"] == (b"kfcompanion:1|" + b"cp_0123456789").hex()  # as service._reconnect builds it
    assert pairing.parse_qr(G["qr"])["a"] == ["192.168.1.20:51515", "[fd12::20]:51515"]


def test_the_phones_hello_signature_verifies_on_the_pc() -> None:
    hello = json.loads(G["phone"]["hello"])
    noise_public = noise.KeyPair.from_private(bytes.fromhex(G["phone"]["noise_secret"])).public
    monitor = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), pairing.unb64(hello["monitor_key"], 65))
    monitor.verify(pairing.unb64(hello["signature"]), pairing.device_statement(noise_public, G["request_id"]),
                   ec.ECDSA(hashes.SHA256()))


def test_the_phones_command_signature_verifies_in_the_channel(tmp_path: Path) -> None:
    from fabric_desktop.integrations.store import IntegrationStore
    hello = json.loads(G["phone"]["hello"])
    store = IntegrationStore(tmp_path / "i.sqlite")
    client = store.add_companion("Golden phone", {"monitor": hello["monitor_key"], "operational": hello["operational_key"]},
                                 ["READ_METADATA", "RUN_SAVED_ITEMS"], time.time() + 60)
    c = channel.CompanionChannel(None, None, client, HH, "companion-lan", channel.Commands())  # type: ignore[arg-type]
    cmd = G["command"]
    signed = channel.statement(HH, cmd["request_id"], cmd["call"], cmd["target"])
    assert c._signed(G["phone"]["command_sig"], signed)
    assert not c._signed(G["phone"]["command_sig"], channel.statement(HH, cmd["request_id"], cmd["call"], "sql:other"))
