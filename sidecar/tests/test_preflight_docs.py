"""A preflight batch runs the same Docs build checks as docs.yml (ci.yml's docs-preflight job)."""

from __future__ import annotations

from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"


def _job(name: str, job: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))["jobs"][job]


def _runs(job: dict) -> list[str]:
    return [step["run"] for step in job["steps"] if "run" in step]


def test_a_preflight_runs_every_check_the_docs_build_runs():
    assert _runs(_job("ci.yml", "docs-preflight")) == _runs(_job("docs.yml", "build"))


def test_only_a_preflight_push_runs_it_and_it_publishes_nothing():
    job = _job("ci.yml", "docs-preflight")
    assert job["if"] == "github.event_name == 'push' && github.ref != 'refs/heads/main'"
    assert "permissions" not in job  # the workflow's read-only token
    assert not any("upload" in step.get("uses", "") or "deploy" in step.get("uses", "") for step in job["steps"])
    # ci.yml runs on push only for main and preflight branches, so the condition means a preflight.
    on = yaml.safe_load((WORKFLOWS / "ci.yml").read_text(encoding="utf-8"))[True]
    assert on["push"]["branches"] == ["main", "preflight/**", "claude/**-preflight-batch-*"]
