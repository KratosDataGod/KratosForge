"""Databricks Associate capstone C1 (retail lakehouse, bronze to gold from arriving order files): the
reference solution passes on the practice and hidden files, and every planted wrong answer fails, graded
by pyspark_lab.grade exactly as self_test does.

One run of C1 takes several seconds and grade() runs the reference once per checked table and data set,
so a plain self_test of the solution and nine wrong answers would run the reference over a hundred
times, past the suite's time limit for one test. Here the reference's runs are memoized: the first run on
each data set is kept and later ones copy its workspace. The learner side (each answer's practice, hidden and rerun runs) is never cached."""

from __future__ import annotations

import hashlib
import shutil
import tempfile
from pathlib import Path

import pytest

from fabric_desktop.academy import exercises, pyspark_lab

PACK = "dbx-de-associate"
EID = "C1"
# Each wrong answer is a mistake in a different stage, and fails the check of that stage's table.
STAGES = {
    "wrong-old-schema-drops-channel.py": ("ingest: schema change", "bronze.orders"),
    "wrong-new-checkpoint-each-run.py": ("ingest: incremental", "bronze.orders"),
    "wrong-oldest-version-wins.py": ("silver: latest record", "silver.orders"),
    "wrong-merge-never-deletes.py": ("silver: MERGE", "silver.orders"),
    "wrong-one-timestamp-format.py": ("silver: cleaning", "silver.orders_quarantine"),
    "wrong-null-qty-passes-rules.py": ("quality rules", "silver.orders_quarantine"),
    "wrong-customers-not-distinct.py": ("gold aggregate", "gold.daily_sales"),
    "wrong-bi-view-inner-join.py": ("BI view", "gold.sales_for_bi"),
    "wrong-reconciliation-counts-bronze-rows.py": ("reconciliation", "ops.reconciliation"),
}


@pytest.fixture(scope="module")
def grade():
    """grade(code): pyspark_lab.grade of ``code``, with the reference's runs memoized by data set."""
    ex = exercises.get(PACK, EID)
    ref = pyspark_lab.reference(PACK, EID)
    keep = Path(tempfile.mkdtemp(prefix="kf-c1-ref-"))
    cache: dict[str, Path] = {}

    def data_key(work: Path) -> str:
        """Which data set a fresh workspace holds: its landing table's rows."""
        rows = pyspark_lab._rows(work, "landing.order_drops")
        return hashlib.sha256(repr(rows).encode()).hexdigest()

    def runner(work: Path, code: str) -> dict:
        if code != ref["solution"]:
            return pyspark_lab.run_reference(work, code)
        key = data_key(work)
        if key not in cache:
            result = pyspark_lab.run_reference(work, code)
            if result["status"] != "ok":
                return result
            cache[key] = keep / key
            shutil.copytree(work, cache[key])
        shutil.copytree(cache[key], work, dirs_exist_ok=True)
        return {"status": "ok", "exit_code": 0, "stdout": "", "stderr": ""}

    def run(code: str) -> dict:
        return pyspark_lab.grade(ex, ref["setup"], ref["hidden"], code, ref["solution"], runner, ref["assets"])

    run.ref = ref  # type: ignore[attr-defined]
    try:
        yield run
    finally:
        shutil.rmtree(keep, ignore_errors=True)
        pyspark_lab.cleanup_package()


def test_c1_has_no_problems_and_is_a_capstone_of_its_objectives():
    assert [p for p in exercises.problems() if p.startswith(f"{PACK} {EID}") or f" {EID}:" in p] == []
    ex = exercises.get(PACK, EID)
    assert ex["class"] == "local_verified" and ex["adapter"] == "pyspark_lab" and ex["minutes"] <= 240
    assert ex["status"] == "draft" and ex["version"] == 1
    cert = exercises.registry.certification(PACK)
    listed = {o["id"] for o in exercises.registry.objectives(cert) if EID in o.get("capstones", [])}
    assert listed == set(ex["objectives"]) == {"2.1", "2.3", "3.1", "3.4", "3.6", "3.7"}


def test_c1_checks_hidden_data_reruns_and_reconciliation():
    checks = exercises.get(PACK, EID)["validation"]
    hidden = {c["table"] for c in checks if c["kind"] == "result_matches" and c.get("data") == "hidden"}
    assert {"bronze.orders", "silver.orders", "silver.orders_quarantine", "gold.daily_sales",
            "ops.reconciliation"} <= hidden
    assert {c["table"] for c in checks if c["kind"] == "idempotent"} == {"bronze.orders", "gold.daily_sales"}
    ex = exercises.get(PACK, EID)
    assert any("Auto Loader" in s and "can't run on this PC" in s for s in ex["does_not_verify"])


def test_every_wrong_answer_is_for_a_distinct_stage():
    grading = exercises.registry.ROOT / PACK / "grading" / EID
    assert sorted(p.name for p in grading.glob("wrong-*.py")) == sorted(STAGES)
    assert len({stage for stage, _ in STAGES.values()}) == len(STAGES) >= 5


def test_the_reference_passes_on_practice_and_hidden_data(grade):
    result = grade(grade.ref["solution"])
    assert result["passed"], [r for r in result["results"] if not r["passed"]]


@pytest.mark.parametrize("name", sorted(STAGES))
def test_each_wrong_answer_runs_and_fails(grade, name):
    result = grade(grade.ref["wrong"][name])
    assert not result["passed"], f"{name} passed"
    # The mistake is in the tables, not a crash: every wrong answer runs to the end.
    assert not any(r.get("ungraded") for r in result["results"]), result["results"]
    checks = exercises.get(PACK, EID)["validation"]
    failed = {c["table"] for c, r in zip(checks, result["results"], strict=True)
              if c["kind"] == "result_matches" and c.get("data") == "practice" and not r["passed"]}
    assert STAGES[name][1] in failed, failed


def test_the_starter_runs_but_fails(grade):
    result = grade(grade.ref["starter"])
    assert not result["passed"]
    assert not any(r.get("ungraded") for r in result["results"]), result["results"]
