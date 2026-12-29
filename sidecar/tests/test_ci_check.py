"""`fabric-desktop ci check` (PB-145, WR-1102): a project's checks and a deploy plan for a team's CI pipeline.

Every check reads files only; these tests block HTTP, sign-in, the platform and OneLake while it runs. The
example pipelines in examples/ci are run here too, command for command, against a fake repository, so the
sidecar suite's Windows job runs them on a Windows runner.
"""

from __future__ import annotations

import json
import re
import shlex
import shutil
import sys
import time
from pathlib import Path

import pytest
import yaml

from fabric_desktop import ci, cli
from fabric_desktop.central import policy_package as pp
from fabric_desktop.meta.templates import init_project
from test_deploy_preview import WS, source
from test_policy_package import _block, mark_pii, publish, svc  # noqa: F401 - svc is a fixture

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "ci"
OTHER_WS = "77777777-2222-3333-4444-555555555555"


def run(argv: list[str], capsys) -> tuple[int, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as stop:
        cli.main(["ci", "check", *argv])
    return int(stop.value.code), capsys.readouterr().out


def report(argv: list[str], capsys) -> tuple[int, dict]:
    code, out = run([*argv, "--json"], capsys)
    return code, json.loads(out)


@pytest.fixture(autouse=True)
def own_sys_path(monkeypatch):
    """The policy part takes the working folder off sys.path; give it a copy, so the rest of the run keeps it."""
    monkeypatch.setattr(sys, "path", list(sys.path))


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.delenv("KRATOSFORGE_POLICY_PACKAGE_SHA256", raising=False)
    root = tmp_path / "proj"
    init_project(root, "3")
    return root


# --------------------------------------------------------------------------- the project's own checks

def test_a_clean_project_passes_with_exit_0_and_says_nothing_signed_in(project, capsys, monkeypatch):
    blocked = _block(monkeypatch)
    code, out = run(["--project", str(project)], capsys)
    assert code == 0
    assert out.splitlines() == ["PASSED: save gate: 6 entities pass the save gate", "PASSED: tests: 1 passed, 0 failed",
                                "Result: passed (exit 0). Nothing signed in or wrote to Fabric."]
    code, rep = report(["--project", str(project)], capsys)
    assert code == 0 and rep["status"] == "passed" and rep["exit_code"] == 0 and rep["report_version"] == 1
    assert [c["name"] for c in rep["checks"]] == ["save_gate", "tests"]
    assert rep["signed_in"] is False and rep["wrote_to_fabric"] is False
    assert rep["checks"][1]["tests"] == [{"id": "tests/test_common.py::test_round_money", "status": "passed",
                                          "seconds": rep["checks"][1]["tests"][0]["seconds"], "message": ""}]
    assert blocked == []


def test_a_failing_project_test_fails_with_exit_1_and_names_the_test(project, capsys):
    (project / "tests" / "test_more.py").write_text("def test_math():\n    assert 1 + 1 == 3, 'math is off'\n",
                                                   encoding="utf-8")
    code, out = run(["--project", str(project)], capsys)
    assert code == 1
    assert "FAILED: tests: 1 passed, 1 failed" in out
    assert "  error: test tests/test_more.py::test_math failed: AssertionError: math is off" in out
    assert out.splitlines()[-1] == "Result: failed (exit 1). Nothing signed in or wrote to Fabric."


def test_a_broken_entity_fails_the_save_gate(project, capsys):
    (project / "metadata" / "entities" / "silver.broken.toml").write_text("this is = = not toml\n", encoding="utf-8")
    code, rep = report(["--project", str(project)], capsys)
    gate = rep["checks"][0]
    assert code == 1 and gate["name"] == "save_gate" and gate["status"] == "failed"
    assert gate["finding_count"] >= 1 and "silver.broken" in json.dumps(gate["findings"])


def test_a_folder_that_isnt_a_project_and_nothing_to_check_exit_2(tmp_path, capsys, project):
    code, out = run(["--project", str(tmp_path / "nowhere")], capsys)
    assert code == 2 and "isn't a metadata project folder" in out
    code, out = run([], capsys)
    assert code == 2 and out.startswith("Nothing to check")


def test_the_report_file_holds_the_same_report(project, tmp_path, capsys):
    out_file = tmp_path / "kratosforge-ci.json"
    code, rep = report(["--project", str(project), "--report", str(out_file)], capsys)
    saved = json.loads(out_file.read_text(encoding="utf-8"))
    assert code == 0 and saved["checks"] == rep["checks"] and saved["status"] == "passed"


def test_a_project_that_cant_be_opened_or_a_check_that_breaks_is_refused_not_failed(project, capsys, monkeypatch):
    (project / "layers.toml").write_text("[[layers]\nname = = broken\n", encoding="utf-8")
    code, rep = report(["--project", str(project)], capsys)
    assert code == 2 and [(c["name"], c["status"]) for c in rep["checks"]] == [("code", "refused")]
    assert "ended without a result (exit 1)" in rep["checks"][0]["findings"][0]["text"]


def test_a_check_that_raises_is_refused_and_the_others_still_run(project, tmp_path, capsys, monkeypatch):
    def broken(*_args, **_kwargs):
        raise RuntimeError("the plan broke")
    monkeypatch.setattr(ci, "deploy_plan", broken)
    code, rep = report(["--project", str(project), "--deploy-env", "TEST", "--repo", str(source(tmp_path))], capsys)
    assert code == 2 and [(c["name"], c["status"]) for c in rep["checks"]] == [
        ("deploy_plan", "refused"), ("save_gate", "passed"), ("tests", "passed")]
    assert rep["checks"][0]["findings"] == [{"level": "error", "text": "RuntimeError: the plan broke"}]


def test_a_report_file_that_cant_be_written_refuses_the_run(project, tmp_path, capsys):
    (tmp_path / "a-file").write_text("x", encoding="utf-8")
    code, out = run(["--project", str(project), "--report", str(tmp_path / "a-file" / "r.json")], capsys)
    assert code == 2 and "Result: passed (exit 0)" in out  # every check passed, but the promised report is missing


def test_a_project_with_no_tests_says_so(project, capsys):
    shutil.rmtree(project / "tests")
    code, rep = report(["--project", str(project)], capsys)
    assert code == 0 and rep["checks"][1]["summary"] == "no tests in tests/test_*.py"


# --------------------------------------------------------------------------- governance

def _package(svc, tmp_path) -> tuple[Path, str]:  # noqa: F811
    mark_pii(svc)
    publish(svc, "sensitive-columns-labelled", "labels")
    out = svc.governance_package_export(out=str(tmp_path / "policies.json"))
    return tmp_path / "policies.json", out["sha256"]


def test_governance_runs_from_a_pinned_package_and_fails_on_an_unexcepted_error(svc, tmp_path, capsys, monkeypatch):  # noqa: F811
    file, sha = _package(svc, tmp_path)
    proj = str(tmp_path / "crm")
    blocked = _block(monkeypatch)
    code, rep = report(["--project", proj, "--package", str(file), "--expect-sha256", sha, "--require-pin"], capsys)
    gov = rep["checks"][0]
    assert code == 1 and gov["name"] == "governance" and gov["status"] == "failed" and gov["pinned"] is True
    assert gov["findings"][0]["text"].startswith("silver.customers#") and gov["findings"][0]["rule"]
    monkeypatch.setenv("KRATOSFORGE_POLICY_PACKAGE_SHA256", sha)  # the protected CI variable, as the examples set it
    code, rep = report(["--project", proj, "--package", str(file)], capsys)
    assert code == 1 and rep["checks"][0]["pinned"] is True
    assert blocked == []


def test_governance_refuses_with_exit_2_unpinned_or_with_another_package(svc, tmp_path, capsys, monkeypatch):  # noqa: F811
    file, sha = _package(svc, tmp_path)
    proj = str(tmp_path / "crm")
    monkeypatch.delenv("KRATOSFORGE_POLICY_PACKAGE_SHA256", raising=False)
    code, rep = report(["--project", proj, "--package", str(file), "--require-pin"], capsys)
    assert code == 2 and rep["status"] == "refused" and rep["checks"][0]["status"] == "refused"
    assert "--require-pin" in rep["checks"][0]["findings"][0]["text"]
    code, rep = report(["--project", proj, "--package", str(file), "--expect-sha256", "0" * 64], capsys)
    assert code == 2 and rep["checks"][0]["status"] == "refused"
    # A refused governance check outranks a failed one elsewhere: the run is refused, not failed.
    (tmp_path / "crm" / "tests" / "test_more.py").write_text("def test_x():\n    assert False\n", encoding="utf-8")
    code, rep = report(["--project", proj, "--package", str(file), "--expect-sha256", "0" * 64], capsys)
    assert code == 2 and {c["status"] for c in rep["checks"]} == {"passed", "failed", "refused"}
    code, out = run(["--package", str(file), "--deploy-env", "TEST"], capsys)
    assert code == 2 and "give --project too" in out
    code, out = run(["--project", proj, "--max-age", "-1"], capsys)
    assert code == 2 and "--max-age" in out
    assert pp  # the package module the check reads


def test_without_a_package_or_pin_governance_doesnt_run(project, capsys):
    code, rep = report(["--project", str(project)], capsys)
    assert "governance" not in [c["name"] for c in rep["checks"]]


def test_a_project_test_that_ends_the_process_cant_skip_governance_or_pass_the_run(svc, tmp_path, capsys,  # noqa: F811
                                                                                    monkeypatch):
    """The tests are the pull request's code: os._exit(0) in one ends only their child process (Security, #4093)."""
    file, sha = _package(svc, tmp_path)
    proj = tmp_path / "crm"
    (proj / "tests" / "test_zz_exit.py").write_text("import os\nos._exit(0)\n", encoding="utf-8")
    code, rep = report(["--project", str(proj), "--package", str(file), "--expect-sha256", sha, "--require-pin"], capsys)
    assert code == 2
    assert [(c["name"], c["status"]) for c in rep["checks"]] == [("governance", "failed"), ("code", "refused")]
    assert "ended without a result (exit 0)" in rep["checks"][1]["findings"][0]["text"]
    # Nor can a test reach this process to change the governance check: it runs in another process, after it.
    (proj / "tests" / "test_zz_exit.py").write_text(
        "import sys\n\ndef test_patch():\n    m = sys.modules.get('fabric_desktop.cli')\n"
        "    if m:\n        m.unexcepted_errors = lambda result: []\n", encoding="utf-8")
    code, rep = report(["--project", str(proj), "--package", str(file), "--expect-sha256", sha], capsys)
    assert code == 1 and [(c["name"], c["status"]) for c in rep["checks"]] == [
        ("governance", "failed"), ("save_gate", "passed"), ("tests", "passed")]


def test_project_python_never_runs_in_the_policy_part(svc, tmp_path, capsys, monkeypatch):  # noqa: F811
    """A hook whose module ends the process, and a module named like one the engine imports later, can't change the
    policy result: the policy part imports no project Python, and the working folder is off sys.path (Security)."""
    file, sha = _package(svc, tmp_path)
    proj = tmp_path / "crm"
    (proj / "transforms" / "evil.py").write_text("import os\nos._exit(0)\n\ndef f(df):\n    return df\n",
                                                 encoding="utf-8")
    entity = proj / "metadata" / "entities" / "silver.customers.toml"
    entity.write_text(entity.read_text(encoding="utf-8") + '\n[hooks]\nafter_clean = "transforms.evil:f"\n',
                      encoding="utf-8")
    for name in ("difflib.py", "fnmatch.py"):  # deploy_preview and deploy_source import these lazily
        (proj / name).write_text("import os\nos._exit(0)\n", encoding="utf-8")
    shutil.copytree(source(tmp_path), proj / "fabric")
    monkeypatch.chdir(proj)
    sys.modules.pop("difflib", None)
    for mod in [m for m in sys.modules if m.startswith("fabric_desktop.deploy_")]:
        monkeypatch.delitem(sys.modules, mod)
    argv = ["--project", str(proj), "--package", str(file), "--expect-sha256", sha, "--deploy-env", "TEST",
            "--repo", str(proj), "--deploy-folder", "fabric"]
    code, rep = report([*argv, "--part", "policy"], capsys)
    assert code == 1 and [(c["name"], c["status"]) for c in rep["checks"]] == [
        ("governance", "failed"), ("deploy_plan", "passed")]
    assert not any(m == "transforms.evil" or m.startswith("transforms") for m in sys.modules)
    # The code part imports the hook, in its child: that child ends, and the code check is refused.
    code, rep = report([*argv, "--part", "code"], capsys)
    assert code == 2 and [(c["name"], c["status"]) for c in rep["checks"]] == [("code", "refused")]


def test_tests_that_run_too_long_or_write_a_broken_result_are_refused(project, monkeypatch):
    # A test that leaves a process running, which keeps the child's output open, still stops at the limit.
    (project / "tests" / "test_slow.py").write_text(
        "import subprocess, sys, time\n\ndef test_slow():\n"
        "    subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n    time.sleep(30)\n",
        encoding="utf-8")
    started = time.monotonic()
    [slow] = ci.code_checks(project, seconds=2)
    assert slow["status"] == "refused" and "ran past 2 seconds" in slow["findings"][0]["text"]
    assert time.monotonic() - started < 20  # wall clock: the child is stopped at its time limit, not left waiting
    (project / "tests" / "test_slow.py").write_text(
        "import os, sys\nopen(sys.argv[2], 'w').write('{\"tests\": \"lies\"}')\nos._exit(0)\n", encoding="utf-8")
    [broken] = ci.code_checks(project)
    assert broken["name"] == "code" and broken["status"] == "refused" and "without a result" in broken["findings"][0]["text"]
    gate = '"save_gate": {"errors": [], "entities": 1}'
    good = '{%s, "tests": {"tests": [], "missing": [], "passed": 0, "failed": 0}}' % gate
    path = project / "r.json"
    path.write_text(good, encoding="utf-8")
    assert ci._child_result(path) is not None
    for bad in ('[]', '{"tests": {"tests": [], "missing": [], "passed": 0, "failed": 0}}',
                '{"save_gate": {"errors": [1], "entities": 1}, "tests": {"tests": [], "missing": [], "passed": 0, "failed": 0}}',
                '{"save_gate": {"errors": [], "entities": "1"}, "tests": {"tests": [], "missing": [], "passed": 0, "failed": 0}}',
                '{%s, "tests": {"tests": [], "missing": [], "passed": "1", "failed": 0}}' % gate,
                '{%s, "tests": {"tests": [{"id": 1, "status": "passed"}], "missing": [], "passed": 1, "failed": 0}}' % gate,
                '{%s, "tests": {"tests": [{"id": "x", "status": "fine"}], "missing": [], "passed": 1, "failed": 0}}' % gate,
                '{%s, "tests": {"tests": [], "missing": [3], "passed": 0, "failed": 0}}' % gate, "not json"):
        path.write_text(bad, encoding="utf-8")
        assert ci._child_result(path) is None, bad
    assert ci._child_result(project / "missing.json") is None


# --------------------------------------------------------------------------- the deploy plan

def test_the_deploy_plan_lists_items_order_and_findings_and_notes_what_needs_the_workspace(tmp_path, capsys, monkeypatch):
    blocked = _block(monkeypatch)
    root = source(tmp_path)
    code, rep = report(["--deploy-env", "TEST", "--repo", str(root)], capsys)
    plan = rep["checks"][0]
    assert plan["name"] == "deploy_plan" and plan["plan"]["compared_with_workspace"] is False
    assert {(i["name"], i["type"]) for i in plan["plan"]["items"]} >= {("nb_silver", "Notebook"), ("pl_new", "DataPipeline")}
    assert plan["plan"]["order"].index("nb_gold.Notebook") < plan["plan"]["order"].index("pl_new.DataPipeline")
    # The fixture's ids point at a workspace this plan can't read: notes, never errors, without --workspace-id.
    other = [f for f in plan["findings"] if f["id"] == "dep.other-workspace"]
    assert other and all(f["level"] == "info" and f["text"].endswith("this plan doesn't read the workspace.")
                         for f in other)
    assert code == 0 and plan["status"] == "passed"
    assert "not compared with the workspace" in plan["summary"]
    assert blocked == []


def test_with_the_target_workspace_id_an_id_in_another_workspace_fails(tmp_path, capsys):
    root = source(tmp_path)
    code, rep = report(["--deploy-env", "TEST", "--repo", str(root), "--workspace-id", WS], capsys)
    assert code == 0  # the fixture's ids are in WS itself
    code, rep = report(["--deploy-env", "TEST", "--repo", str(root), "--workspace-id", OTHER_WS], capsys)
    plan = rep["checks"][0]
    assert code == 1 and plan["status"] == "failed"
    assert {f["level"] for f in plan["findings"] if f["id"] == "dep.other-workspace"} == {"error"}
    missing = [f for f in plan["findings"] if f["id"] == "dep.missing"]
    assert all(f["level"] == "info" for f in missing)


def test_a_bad_workspace_id_or_folder_is_refused(tmp_path, capsys):
    root = source(tmp_path)
    code, rep = report(["--deploy-env", "TEST", "--repo", str(root), "--workspace-id", "$(KRATOSFORGE_TEST_WORKSPACE_ID)"],
                       capsys)
    assert code == 2 and "isn't a workspace id" in rep["checks"][0]["findings"][0]["text"]
    code, rep = report(["--deploy-env", "TEST", "--repo", str(tmp_path / "nowhere")], capsys)
    assert code == 2 and rep["checks"][0]["status"] == "refused"


def test_a_broken_item_file_fails_the_plan(tmp_path, capsys):
    root = source(tmp_path)
    (root / "pl_same.DataPipeline" / "pipeline-content.json").write_text("{not json", encoding="utf-8")
    code, rep = report(["--deploy-env", "TEST", "--repo", str(root)], capsys)
    assert code == 1 and any(f["id"] == "check.json" and f["level"] == "error" for f in rep["checks"][0]["findings"])


def test_long_findings_are_clipped_and_counted():
    many = [{"level": "error", "text": "x" * (ci.MAX_MESSAGE + 50)}] * (ci.MAX_FINDINGS + 3)
    check = ci._check("tests", "failed", many, "s", 0.0)
    assert len(check["findings"]) == ci.MAX_FINDINGS and check["finding_count"] == ci.MAX_FINDINGS + 3
    assert len(check["findings"][0]["text"]) == ci.MAX_MESSAGE
    rep = ci.report([check])
    assert ci.text(rep)[-2] == "  … and 3 more in the JSON report"
    assert ci.report([])["status"] == "refused" and ci.exit_code("anything") == 2


# --------------------------------------------------------------------------- the example pipelines

def _commands(pipeline: dict) -> list[str]:
    """Every `fabric-desktop ci check` command in a GitHub Actions or Azure DevOps file's jobs, in order."""
    jobs = pipeline["jobs"]
    steps = [s for job in (jobs.values() if isinstance(jobs, dict) else jobs) for s in job["steps"]]
    return [" ".join(str(s.get("run") or s.get("pwsh")).split()) for s in steps
            if "fabric-desktop ci check" in str(s.get("run") or s.get("pwsh") or "")]


def _expand(command: str, env: dict[str, str]) -> list[str]:
    """The command as PowerShell would pass it: $env:NAME from the step's environment."""
    expanded = re.sub(r"\$env:(\w+)", lambda m: env.get(m.group(1), ""), command)
    return shlex.split(expanded)[3:]  # past "fabric-desktop ci check"


@pytest.mark.parametrize("name", ["github-actions.yml", "azure-pipelines.yml"])
def test_the_example_pipelines_run_green_against_fakes_and_red_when_a_test_fails(name, svc, tmp_path, capsys,  # noqa: F811
                                                                              monkeypatch):
    pipeline = yaml.safe_load((EXAMPLES / name).read_text(encoding="utf-8"))
    variables = pipeline.get("env") or pipeline.get("variables")
    repo = tmp_path / "repo"
    shutil.copytree(tmp_path / "crm", repo / variables["PROJECT"])
    # The checkout's folder isn't named after the project, so project.toml names it, as docs/ci.md says.
    (repo / variables["PROJECT"] / "project.toml").write_text('[project]\nname = "crm"\n', encoding="utf-8")
    publish(svc, "table-names", "table-names")
    sha = svc.governance_package_export(out=str(repo / variables["POLICY_PACKAGE"]))["sha256"]
    shutil.copytree(source(tmp_path), repo / variables["FABRIC_FOLDER"])
    env = dict(variables, TARGET_WORKSPACE_ID=WS)
    monkeypatch.setenv("KRATOSFORGE_POLICY_PACKAGE_SHA256", sha)
    monkeypatch.chdir(repo)
    commands = _commands(pipeline)
    assert len(commands) == 2  # two required jobs: the policy part, then the code part
    policy, code_part = (_expand(c, env) for c in commands)
    assert policy[policy.index("--part") + 1] == "policy" and "--require-pin" in policy
    assert code_part[code_part.index("--part") + 1] == "code" and "--package" not in code_part
    blocked = _block(monkeypatch)
    results = {}
    for argv in (policy, code_part):
        code, out = run(argv, capsys)
        assert code == 0, out
        report_file = argv[argv.index("--report") + 1]
        results[report_file] = [(c["name"], c["status"]) for c in json.loads((repo / report_file).read_text())["checks"]]
    assert list(results.values()) == [[("governance", "passed"), ("deploy_plan", "passed")],
                                      [("save_gate", "passed"), ("tests", "passed")]]
    # The pin is missing (a variable nobody set): the policy job is refused, never green.
    monkeypatch.delenv("KRATOSFORGE_POLICY_PACKAGE_SHA256")
    assert run(policy, capsys)[0] == 2
    monkeypatch.setenv("KRATOSFORGE_POLICY_PACKAGE_SHA256", sha)
    (repo / variables["PROJECT"] / "tests" / "test_more.py").write_text("def test_x():\n    assert False\n",
                                                                        encoding="utf-8")
    assert run(code_part, capsys)[0] == 1 and run(policy, capsys)[0] == 0
    assert blocked == []


@pytest.mark.parametrize("name", ["github-actions.yml", "azure-pipelines.yml"])
def test_the_example_pipelines_get_no_secret_and_pin_the_engine(name):
    text = (EXAMPLES / name).read_text(encoding="utf-8")
    pipeline = yaml.safe_load(text)
    assert "secrets." not in text and "azureSubscription" not in text and "AzureCLI" not in text
    variables = pipeline.get("env") or pipeline.get("variables")
    assert re.fullmatch(r"[0-9a-f]{40}", variables["KRATOSFORGE_REF"])
    assert "@$env:KRATOSFORGE_REF#subdirectory=sidecar" in text
    jobs = pipeline["jobs"]
    if isinstance(jobs, dict):  # GitHub Actions
        assert pipeline["permissions"] == {"contents": "read"} and pipeline[True] == {"pull_request": None}  # YAML 1.1 reads "on" as true
        assert set(jobs) == {"policy", "code"} and {j["runs-on"] for j in jobs.values()} == {"windows-latest"}
        uses = [s["uses"] for j in jobs.values() for s in j["steps"] if "uses" in s]
        assert uses and all(re.search(r"@[0-9a-f]{40}$", u) for u in uses)
        assert all(s["with"]["persist-credentials"] is False for j in jobs.values() for s in j["steps"]
                   if s.get("uses", "").startswith("actions/checkout@"))
    else:
        assert pipeline["pool"] == {"vmImage": "windows-latest"} and pipeline["trigger"] == "none"
        assert [j["job"] for j in jobs] == ["policy", "code"]
        assert all(s["persistCredentials"] is False for j in jobs for s in j["steps"] if "checkout" in s)
