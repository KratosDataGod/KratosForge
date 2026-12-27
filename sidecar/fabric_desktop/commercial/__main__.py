"""python -m fabric_desktop.commercial COMMAND

    check                                   validate the catalog
    matrix                                  print the feature-to-edition matrix
    readiness [capability-id] [--json]      readiness evidence per capability (read-only)
    licence verify FILE [--key KEY_ID=HEX]  verify a signed licence document offline (writes nothing)
                                            (--key trusts that one key, sandbox- ids included: a dev tool)
    licence sandbox [EDITION]               simulated sale -> document -> verify, with an in-memory key
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

from . import billing, catalog, licence, licence_file, readiness


def main(argv: list[str]) -> int:
    command = argv[0] if argv else "check"
    if command == "check":
        data = json.loads(catalog.CATALOG_PATH.read_text(encoding="utf-8"))
        problems = catalog.validate(data)
        print("\n".join(problems) if problems else f"Commercial catalog {data['catalog_version']} is consistent.")
        return 1 if problems else 0
    if command == "matrix":
        matrix = catalog.load().matrix()
        editions = matrix["editions"]
        print("feature | " + " | ".join(editions))
        for row in matrix["rows"]:
            print(row["feature"] + " | " + " | ".join("x" if row["included"][e] else "-" for e in editions))
        print("total | " + " | ".join(str(matrix["totals"][e]) for e in editions))
        return 0
    if command == "readiness":
        args = argv[1:]
        rep = readiness.report(catalog.load(), readiness.load_inventory())
        feature = next((a for a in args if not a.startswith("--")), None)
        if "--json" in args:
            if feature is None:
                print(json.dumps(rep, indent=1))
                return 0
            item = next((i for i in rep["features"] if i["feature"] == feature), None)
            print(json.dumps(item, indent=1) if item else f"Unknown capability {feature!r}.")
            return 0 if item else 1
        out = readiness.text(rep, feature)
        print(out)
        return 1 if out.startswith("Unknown capability") else 0
    if command == "licence":
        return _licence(argv[1:])
    print(__doc__)
    return 2


def _licence(args: list[str]) -> int:
    now = dt.datetime.now(dt.timezone.utc)
    cat = catalog.load()
    if args[:1] == ["verify"] and len(args) >= 2:
        keys = None
        if "--key" in args:
            spec = args[args.index("--key") + 1] if args.index("--key") + 1 < len(args) else ""
            key_id, _, hexed = spec.partition("=")
            try:
                keys = {key_id: bytes.fromhex(hexed)}
            except ValueError:
                print("--key must be KEY_ID=HEX (a 32-byte Ed25519 public key)")
                return 2
        path = Path(args[1])
        if not path.is_file() or path.stat().st_size > licence_file.MAX_BYTES:
            print("Not a licence document (missing, or larger than 64 KB).")
            return 1
        result = licence_file.verify(path.read_bytes(), cat, now, keys=keys)
        _print(result, now)
        return 0 if result.ok else 1
    if args[:1] == ["sandbox"]:
        edition = args[1] if len(args) > 1 else "professional"
        if cat.edition(edition) is None:
            print(f"Unknown edition {edition!r}.")
            return 1
        issuer = billing.SandboxIssuer()
        issuer.record("SANDBOX-ORDER-1", billing.sandbox_payload(edition, now))
        document, result = billing.activate(issuer, billing.LicenceRequest("SANDBOX-ORDER-1"), cat, now,
                                            keys=issuer.keys())
        print(f"Sandbox issuer {issuer.key_id} (key in memory only) signed {len(document or b'')} bytes.")
        _print(result, now)
        return 0 if result.ok else 1
    print(__doc__)
    return 2


def _print(result: licence_file.Verification, now: dt.datetime) -> None:
    out = result.as_dict()
    if result.licence is not None:
        out["summary"] = licence.summary(result.licence, now)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
