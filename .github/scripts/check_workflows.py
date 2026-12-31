"""Fail when a workflow file under .github/workflows can't be read as a GitHub Actions workflow.

GitHub only reports a broken workflow file after it has merged (the docs site stopped deploying
when one did). This reads every file as YAML and checks the shape Actions needs: a trigger
(``on``), and jobs that each name a runner or a reusable workflow, with steps that each ``run``
or ``uses`` something. It doesn't check expressions or contexts.

A runner must be a named image (ubuntu-24.04, windows-2025-vs2026), never a ``-latest`` label: GitHub
moves those to a new image on its own schedule, and the move to Ubuntu 26.04 turned every pull
request's browser tests red at once. ``${{ matrix.<key> }}`` is checked against each value the
job's matrix gives that key. A job may also choose a self-hosted runner with
``${{ <condition> && fromJSON('["self-hosted", ...]') || matrix.<key> }}``; any job that can reach a
self-hosted runner must have ``github.event.pull_request.head.repo.full_name == github.repository`` (or
``github.event_name != 'pull_request' || ...`` with it) as a top-level ``&&`` term of that condition,
is never in a pull_request_target workflow, and uses no ``secrets.*`` and no ``environment``.

It also holds the workflows to four supply-chain and token rules:
- Every action is pinned to a full commit (``owner/repo@<40 hex>``), or is a local ``./`` action or a
  ``docker://`` image pinned by digest: a tag or branch can be moved to other code after review.
- Every job's token is scoped: a top-level ``permissions`` or one on the job (never ``write-all``), so a
  job never runs with the repository's default token rights.
- Text someone outside the repository can set (``github.event.*``, ``github.head_ref``) and dispatch
  ``inputs.*`` never sit inside a ``run`` or a ``script``: Actions pastes them into the script before it
  runs, so they reach the step through ``env`` instead.
- A ``pull_request_target`` workflow (it has secrets and a write token) checks out only the base
  commit, never the pull request's head.

Usage: python .github/scripts/check_workflows.py [folder]   (default: .github/workflows)
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml


_MATRIX = re.compile(r"^\$\{\{\s*matrix\.([A-Za-z0-9_-]+)\s*\}\}$")
# A runner choice: ${{ <condition> && fromJSON('["self-hosted", ...]') || matrix.<key> }}. The labels are
# the listed ones plus every value of the matrix key.
_CHOICE = re.compile(r"^\$\{\{(?P<cond>.*)&&\s*fromJSON\('(?P<labels>\[[^']*\])'\)\s*\|\|\s*matrix\.(?P<key>[A-Za-z0-9_-]+)\s*\}\}$", re.S)
# What a self-hosted choice's condition must hold: a pull request's branch is in this repository, so a
# fork's code (the repository is public) never runs on the maintainer's machine.
# It must be one of the top-level && terms, alone or as "not a pull request, or the same repository", so
# no || elsewhere in the condition can step around it.
_SAME_REPO = "github.event.pull_request.head.repo.full_name == github.repository"
_GUARDS = {_SAME_REPO, f"github.event_name != 'pull_request' || {_SAME_REPO}"}


def _split(cond: str, op: str) -> list[str]:
    """The parts of an expression between top-level ``op`` (outside brackets and quotes)."""
    out, depth, quote, start = [], 0, False, 0
    for i, ch in enumerate(cond):
        if ch == "'":
            quote = not quote
        elif not quote and ch == "(":
            depth += 1
        elif not quote and ch == ")":
            depth -= 1
        elif not quote and depth == 0 and cond.startswith(op, i):
            out.append(cond[start:i])
            start = i + len(op)
    out.append(cond[start:])
    return out


def _terms(cond: str) -> list[str]:
    """The top-level && terms of an expression, each without its outer brackets and spacing.

    Empty when the expression has a top-level ||: && binds tighter, so "a || b && guard" is
    "a || (b && guard)" and holds without the guard. Such a condition has no terms to trust."""
    if len(_split(cond, "||")) > 1:
        return []
    return [_unwrap(term) for term in _split(cond, "&&")]


def _unwrap(term: str) -> str:
    """The term without spacing and without brackets that wrap all of it: "((a || b))" is "a || b"."""
    term = " ".join(term.split())
    while term.startswith("(") and _closing(term) == len(term) - 1:
        term = " ".join(term[1:-1].split())
    return term


def _closing(text: str) -> int:
    """Where the bracket that opens ``text`` closes, or -1."""
    depth = 0
    for at, ch in enumerate(text):
        depth += (ch == "(") - (ch == ")")
        if depth == 0:
            return at
    return -1
_PINNED = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+@[0-9a-f]{40}$")
_DIGEST = re.compile(r"^docker://[^@\s]+@sha256:[0-9a-f]{64}$")
# What a ${{ }} inside a script must not name: the event's text (titles, branch names, comments) and
# dispatch inputs. Anything else (github.sha, needs.*.outputs, steps.*.outputs, vars, secrets) is the
# repository's own or comes through a step the workflow wrote.
_EXPRESSION = re.compile(r"\$\{\{.*?\}\}", re.S)   # up to the first }}, so a brace inside format('{0}') is kept
_UNTRUSTED = re.compile(r"\bgithub\s*(\.\s*(event|head_ref)\b|\[\s*['\"](event|head_ref)['\"])|\binputs\s*[.\[]")


def runners(job: dict[str, Any]) -> list[str] | None:
    """The runner labels a job can run on, or None when its runs-on can't be read without running it."""
    runs_on = job.get("runs-on")
    out: list[str] = []
    choice = _CHOICE.match(runs_on.strip()) if isinstance(runs_on, str) else None
    if choice:
        try:
            listed = json.loads(choice["labels"])
        except ValueError:
            return None
        if not isinstance(listed, list) or not all(isinstance(v, str) for v in listed):
            return None
        out += listed
        runs_on = f"${{{{ matrix.{choice['key']} }}}}"
    labels = runs_on if isinstance(runs_on, list) else [runs_on]
    for label in labels:
        found = _MATRIX.match(label) if isinstance(label, str) else None
        if found:
            matrix = (job.get("strategy") or {}).get("matrix") or {}
            values = matrix.get(found[1], []) if isinstance(matrix, dict) else []
            values = [*(values if isinstance(values, list) else [values]),
                      *(e[found[1]] for e in matrix.get("include", []) if isinstance(e, dict) and found[1] in e)]
            if not values or not all(isinstance(v, str) for v in values):
                return None
            out += values
        elif isinstance(label, str) and "${{" not in label:
            out.append(label)
        else:
            return None
    return out


def unpinned(uses: Any) -> bool:
    """True when ``uses`` names an action or reusable workflow by something that can move."""
    if not isinstance(uses, str):
        return True
    return not (uses.startswith("./") or _PINNED.match(uses) or _DIGEST.match(uses))


def problems(path: Path) -> list[str]:
    try:
        doc: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        return [f"{path.name}: not valid YAML: {' '.join(str(exc).split())}"]
    if not isinstance(doc, dict):
        return [f"{path.name}: not a mapping"]
    out = []
    # YAML 1.1 reads a bare `on` key as true.
    if "on" not in doc and True not in doc:
        out.append(f"{path.name}: no `on` trigger")
    jobs = doc.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        return [*out, f"{path.name}: no jobs"]
    on = doc.get("on", doc.get(True))
    target = "pull_request_target" in (on if isinstance(on, (dict, list)) else [on])
    for name, job in jobs.items():
        where = f"{path.name}: job {name}"
        if not isinstance(job, dict):
            out.append(f"{where} is not a mapping")
            continue
        if "permissions" not in doc and "permissions" not in job:
            out.append(f"{where} has no permissions; give it (or the workflow) the token rights it needs, "
                       "for example contents: read")
        if "write-all" in (doc.get("permissions"), job.get("permissions")):
            out.append(f"{where} gives its token write-all; name only the rights it needs")
        if "uses" in job:   # a reusable workflow
            if unpinned(job["uses"]):
                out.append(f"{where} uses {job['uses']}, which isn't pinned to a commit")
            continue
        if "runs-on" not in job:
            out.append(f"{where} has no runs-on")
        else:
            labels = runners(job)
            if labels is None:
                out.append(f"{where}: runs-on can't be checked; name the image or use ${{{{ matrix.<key> }}}}")
            if labels and "self-hosted" in labels:
                choice = _CHOICE.match(job["runs-on"].strip()) if isinstance(job["runs-on"], str) else None
                if target or not choice or not _GUARDS & set(_terms(choice["cond"])):
                    out.append(f"{where} can run on a self-hosted runner without the same-repository check "
                               f"({_SAME_REPO}) as a top-level && term; a fork's pull request must never reach it")
                # The runner is a person's PC: a job there gets no secret and no deployment environment.
                if "environment" in job or re.search(r"\bsecrets\s*[.\[]", yaml.safe_dump(job)):
                    out.append(f"{where} can run on a self-hosted runner and uses secrets or an environment; "
                               "jobs with secrets (release, promote, signing) stay on hosted runners")
            for label in labels or []:
                if label.endswith("-latest"):
                    out.append(f"{where} runs on {label}, which GitHub moves to new images on its own; "
                               "name the image (for example ubuntu-24.04 or windows-2025-vs2026)")
        steps = job.get("steps")
        if not isinstance(steps, list) or not steps:
            out.append(f"{where} has no steps")
            continue
        for i, step in enumerate(steps, 1):
            if not isinstance(step, dict) or ("run" in step) == ("uses" in step):
                out.append(f"{where}, step {i}: needs exactly one of run or uses")
                continue
            if "uses" in step and unpinned(step["uses"]):
                out.append(f"{where}, step {i}: {step['uses']} isn't pinned to a commit (owner/repo@<40 hex>)")
            with_ = step.get("with") if isinstance(step.get("with"), dict) else {}
            for key, script in (("run", step.get("run")), ("script", with_.get("script"))):
                found = next((e for e in _EXPRESSION.findall(script) if _UNTRUSTED.search(e)), None) \
                    if isinstance(script, str) else None
                if found:
                    out.append(f"{where}, step {i}: {found} is pasted into its {key}; pass it through env")
            if target and str(step.get("uses", "")).startswith("actions/checkout@"):
                ref = str(with_.get("ref", ""))
                if ref and ref.replace(" ", "") not in ("${{github.sha}}", "${{github.event.pull_request.base.sha}}"):
                    out.append(f"{where}, step {i}: a pull_request_target workflow checks out {ref}; "
                               "check out only the base (github.sha)")
                repo = str(with_.get("repository", ""))
                if repo and repo.replace(" ", "") != "${{github.repository}}":   # a fork's code, whatever the ref
                    out.append(f"{where}, step {i}: a pull_request_target workflow checks out {repo}; "
                               "check out only this repository's base")
    return out


def main(argv: list[str]) -> int:
    folder = Path(argv[1]) if len(argv) > 1 else Path(".github/workflows")
    files = sorted([*folder.glob("*.yml"), *folder.glob("*.yaml")])
    if not files:
        print(f"No workflow files in {folder}.")
        return 1
    found = [p for f in files for p in problems(f)]
    for p in found:
        print(f"::error::{p}")
    print(f"{len(files)} workflow files read, {len(found)} problems.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
