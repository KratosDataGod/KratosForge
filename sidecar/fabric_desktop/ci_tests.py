"""The child process that runs a project's save gate and tests for ``ci check`` (PB-145):
``python -m fabric_desktop.ci_tests <project folder> <result file>``.

Both import the project's own Python, which is the pull request's code (the save gate checks that each hook and
custom step imports; the tests are code). Run in the CLI's process it could end it early with exit 0, or change
the policy checks. Here it can only end or misreport this process: the parent runs the policy checks itself,
refuses the code check when no well-formed result comes back, and picks the exit code.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    from . import jsonfile
    from .meta import Project, testing
    from .meta.project import validate

    folder, out = argv
    project = Project(folder)
    gate = {"errors": validate(project), "entities": len(project.entities)}
    result = {"save_gate": gate, "tests": testing.run(project)}
    jsonfile.write_text(Path(out), json.dumps(result, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
