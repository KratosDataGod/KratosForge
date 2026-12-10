"""Run one parameter.yml regex rule over files in a separate process (PB-041, WR-528).

Python's re can't be stopped once it starts, and a repository's parameter.yml chooses the pattern, so a
pattern that backtracks badly could hang the engine. deploy_source sends each regex rule here and kills
this process when it passes its time limit. Reads JSON on stdin, writes JSON on stdout, touches no file.

stdin: {"pattern", "ignore_case", "value", "files": [[key, text], ...]}
stdout: {"results": [[key, new_text, count], ...]} for the files that changed.
"""

from __future__ import annotations

import json
import re
import sys
from typing import Any


def replace_group_one(pattern: str, ignore_case: bool, value: str, files: list[list[str]]) -> list[list[Any]]:
    """Replace capture group 1 of each match with ``value``, literally (no backreferences)."""
    rx = re.compile(pattern, re.IGNORECASE if ignore_case else 0)

    def swap(m: re.Match[str]) -> str:
        if m.start(1) < 0:  # group 1 didn't take part in this match: leave it
            return m.group(0)
        whole = m.group(0)
        return whole[:m.start(1) - m.start(0)] + value + whole[m.end(1) - m.start(0):]

    out: list[list[Any]] = []
    for key, text in files:
        new, n = rx.subn(swap, text)
        if n:
            out.append([key, new, n])
    return out


def main() -> None:
    job = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    results = replace_group_one(str(job["pattern"]), bool(job["ignore_case"]), str(job["value"]), job["files"])
    sys.stdout.buffer.write(json.dumps({"results": results}, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    main()
