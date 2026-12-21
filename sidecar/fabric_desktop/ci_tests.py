"""The child process that runs a project's tests for ``ci check`` (PB-145): ``python -m fabric_desktop.ci_tests
<project folder> <result file>``.

The tests are the pull request's own Python. Run in the CLI's process they could end it early with exit 0, or
change the other checks, before governance ran. Here they can only end or misreport this process: the parent
runs every other check itself, refuses the tests check when no well-formed result comes back, and picks the
exit code.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    from .meta import Project, testing

    folder, out = argv
    result = testing.run(Project(folder))
    Path(out).write_text(json.dumps(result, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
