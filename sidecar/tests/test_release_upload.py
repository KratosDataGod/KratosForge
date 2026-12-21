"""Preview's upload retries each file, so one failed upload can't leave the release without it (WR-1000).

`gh release upload --clobber` deletes a release's file before uploading the new one. An HTTP 500 part way
through main CI's Preview publish once left "latest" with no kratosforge.exe or engine until the next merge.
These run .github/scripts/release_upload.sh against a stand-in `gh` that fails a chosen number of times.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".github" / "scripts" / "release_upload.sh"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None or sys.platform == "win32", reason="needs bash")

# Records each call, and fails the first $FAILS calls for each file.
FAKE_GH = """#!/usr/bin/env bash
echo "$*" >> "$CALLS"
file=$4
n=$(grep -c " $file --clobber$" "$CALLS" || true)
[ "$n" -gt "${FAILS:-0}" ]
"""


def _run(tmp_path: Path, *args: str, fails: int = 0, pause: str = "0") -> tuple[subprocess.CompletedProcess, list[str]]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text(FAKE_GH, encoding="utf-8")
    gh.chmod(0o755)
    calls = tmp_path / "calls.txt"
    calls.write_text("", encoding="utf-8")
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "CALLS": str(calls),
           "FAILS": str(fails), "RETRY_PAUSE": pause}
    done = subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=60)
    return done, calls.read_text(encoding="utf-8").splitlines()


def test_each_file_is_uploaded_once_in_order_when_nothing_fails(tmp_path):
    done, calls = _run(tmp_path, "latest", "kratosforge.exe", "version.json")
    assert done.returncode == 0, done.stderr
    assert calls == ["release upload latest kratosforge.exe --clobber", "release upload latest version.json --clobber"]


def test_a_failed_upload_is_tried_again_before_the_next_file(tmp_path):
    done, calls = _run(tmp_path, "latest", "kratosforge.exe", "version.json", fails=2)
    assert done.returncode == 0, done.stderr
    assert calls == ["release upload latest kratosforge.exe --clobber"] * 3 + ["release upload latest version.json --clobber"] * 3
    assert "failed (try 2 of 3)" in done.stdout


def test_a_file_that_fails_three_times_stops_the_publish_before_version_json(tmp_path):
    done, calls = _run(tmp_path, "latest", "kratosforge.exe", "version.json", fails=3)
    assert done.returncode == 1
    # version.json names the new build, so it must never go up beside a file that didn't.
    assert calls == ["release upload latest kratosforge.exe --clobber"] * 3
    assert "Couldn't upload kratosforge.exe to the latest release after 3 tries" in done.stdout


@pytest.mark.parametrize("args, pause", [(("latest",), "0"), (("latest", "a.zip"), "soon")])
def test_bad_arguments_upload_nothing(tmp_path, args, pause):
    done, calls = _run(tmp_path, *args, pause=pause)
    assert done.returncode == 2
    assert calls == []


def test_the_preview_publish_uploads_only_through_the_script():
    release = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))["jobs"]["release"]
    run = "\n".join(step.get("run", "") for step in release["steps"])
    assert "gh release upload" not in run
    assert 'release_upload.sh latest kratosforge.exe' in run
    # version.json still goes up on its own, after every other file.
    assert run.index("release_upload.sh latest version.json") > run.index("release_upload.sh latest kratosforge.exe")
    assert run.count('release_upload.sh "$BUILD_TAG" version.json') == 2
