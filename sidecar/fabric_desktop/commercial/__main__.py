"""python -m fabric_desktop.commercial [check | matrix | readiness [capability-id] [--json]]: validate the catalog,
print the feature-to-edition matrix, or report readiness evidence per capability (read-only)."""

from __future__ import annotations

import json
import sys

from . import catalog, readiness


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
        if "--json" in args:
            print(json.dumps(rep, indent=1))
            return 0
        feature = next((a for a in args if not a.startswith("--")), None)
        out = readiness.text(rep, feature)
        print(out)
        return 1 if out.startswith("Unknown capability") else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
