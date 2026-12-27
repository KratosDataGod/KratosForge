"""The test files of one part of the engine suite, balanced by how long each file took (WR-964).

ci.yml's sidecar job runs the suite in parts (sidecar (<os> I/N)). Every N-th file by name gave parts with
the same number of files but not the same time: on 15 December 2026 Windows took 86 and 34 minutes and
Linux 70 and 52, since the slow files fell mostly in part 1. This puts the timed files in parts largest
first, each into the part with the least time so far, and spreads the files with no timing (new ones, or a
timings file that can't be read) over the parts in name order. So:

- every test file is in exactly one part, whatever the timings say;
- for the same files and the same timings file the parts are always the same;
- a missing, unreadable or odd timing never drops a file; it only loses that file its place by time.

    python test_halves.py I/N TIMINGS TESTS_DIR      the part's files, one per line, as TESTS_DIR/<name>
    python test_halves.py --from-junit OUT JUNIT...  write TIMINGS from pytest --junitxml results

TIMINGS is .github/test-timings.json: {"seconds": {"test_x.py": 12.5, ...}}. Refresh it from a green run's
junit files (the sidecar job uploads them as junit-sidecar-<os>-<part>) when the parts drift apart.
"""

from __future__ import annotations

import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path


def usable(seconds: object) -> bool:
    return (isinstance(seconds, (int, float)) and not isinstance(seconds, bool)
            and math.isfinite(seconds) and seconds >= 0)


def split(files: list[str], timings: dict[str, object], parts: int) -> list[list[str]]:
    """Every file in exactly one of ``parts`` lists, each sorted by name."""
    names = sorted(set(files))
    timed = {name: float(timings[name]) for name in names if usable(timings.get(name))}
    loads = [0.0] * parts
    chosen: list[list[str]] = [[] for _ in range(parts)]
    for name in sorted(timed, key=lambda n: (-timed[n], n)):
        least = min(range(parts), key=lambda k: (loads[k], k))
        chosen[least].append(name)
        loads[least] += timed[name]
    for i, name in enumerate(n for n in names if n not in timed):
        chosen[i % parts].append(name)
    return [sorted(part) for part in chosen]


def load(path: Path) -> dict[str, object]:
    """The per-file seconds in a timings file, or nothing when it is missing or not in that shape."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    seconds = data.get("seconds") if isinstance(data, dict) else None
    return seconds if isinstance(seconds, dict) else {}


def part_files(part: str, timings_file: Path, tests: Path) -> list[str]:
    found = re.fullmatch(r"([1-9])/([1-9])", part)
    if not found or int(found[1]) > int(found[2]):
        raise SystemExit(f"part {part!r} isn't I/N with 1 <= I <= N <= 9")
    files = [p.name for p in tests.glob("test_*.py")]
    chosen = split(files, load(timings_file), int(found[2]))[int(found[1]) - 1]
    return [f"{tests.as_posix()}/{name}" for name in chosen]


def from_junit(paths: list[Path]) -> dict[str, float]:
    """Seconds per test file, summed over its test cases (setup and teardown included)."""
    seconds: dict[str, float] = defaultdict(float)
    for path in paths:
        for case in ET.parse(path).iter("testcase"):
            module = next((p for p in case.get("classname", "").split(".") if p.startswith("test_")), None)
            took = case.get("time")
            if module and took:
                seconds[f"{module}.py"] += float(took)
    return {name: round(seconds[name], 1) for name in sorted(seconds)}


def main(argv: list[str]) -> int:
    if argv[:1] == ["--from-junit"] and len(argv) >= 3:
        out = Path(argv[1])
        out.write_text(json.dumps({"seconds": from_junit([Path(p) for p in argv[2:]])}, indent=1) + "\n",
                       encoding="utf-8")
        return 0
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    print("\n".join(part_files(argv[0], Path(argv[1]), Path(argv[2]))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
