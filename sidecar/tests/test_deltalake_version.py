"""pyproject.toml allows only the deltalake versions the engine's tests pass on (WR-185).

constraints.txt pins one version for the app, but anyone installing the engine into their own Python
gets whatever pyproject allows. CI runs the whole engine suite on the pinned version and again on
NEWEST (ci.yml's sidecar compat (deltalake) lane), so pyproject allows up to that minor and none beyond:
delta-rs changes behaviour between minors (1.7 returned history() as a generator and stopped listing
variantType on deletion-vector tables).
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from packaging.requirements import Requirement
from packaging.version import Version

SIDECAR = Path(__file__).resolve().parents[1]

# The newest deltalake pyproject allows, on which CI also runs the whole engine suite.
NEWEST = "1.7.0"


def _allowed():
    deps = tomllib.loads((SIDECAR / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
    return next(Requirement(d) for d in deps if Requirement(d).name == "deltalake").specifier


def _pinned() -> Version:
    [pin] = re.findall(r"^deltalake==(\S+)", (SIDECAR / "constraints.txt").read_text(encoding="utf-8"), re.M)
    return Version(pin)


def test_pyproject_allows_the_pinned_deltalake_and_the_newest_ci_tests():
    assert _pinned() in _allowed() and _allowed().contains(NEWEST)
    assert Version(NEWEST) >= _pinned()


def test_pyproject_allows_no_minor_beyond_the_one_ci_tests():
    newest = Version(NEWEST)
    beyond = Version(f"{newest.major}.{newest.minor + 1}.0")
    assert not _allowed().contains(beyond)
    assert not _allowed().contains(f"{beyond}rc1", prereleases=True)


def test_ci_runs_the_suite_on_the_newest():
    github = SIDECAR.parent / ".github"
    assert "python tests/test_deltalake_version.py" in (github / "scripts" / "compat_tests.sh").read_text(encoding="utf-8")
    for workflow in ("ci.yml", "compat-nightly.yml"):  # every main push, and nightly
        assert "compat_tests.sh deltalake" in (github / "workflows" / workflow).read_text(encoding="utf-8")


if __name__ == "__main__":
    print(NEWEST)
