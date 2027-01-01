"""Forge Block recipes: several configured blocks composed into one notebook (forge_blocks/recipe.py, WR-859)."""

from __future__ import annotations

import json

import pytest

from fabric_desktop import cli
from fabric_desktop import forge_blocks as fb
from fabric_desktop.forge_blocks import recipe as fr
from fabric_desktop.forge_blocks import verify


def _recipe(engine: str = "polars", **over) -> dict:
    r = {"schema": fr.SCHEMA, "name": "Clean customers", "description": "Tidy names, then keep rows with an id and email.",
         "engine": engine, "inputs": ["customers"],
         "steps": [
             {"block": "cleansing.standardize_text", "config": {"source": "customers", "columns": ["email"], "case": "lower"},
              "note": "emails compare in lower case"},
             {"block": "quality.required_fields", "config": {"source": "clean_df", "columns": ["id", "email"], "max_failure_pct": 100}},
             {"block": "quality.unique_key", "config": {"source": "valid_df", "keys": ["email"],
                                                       "valid_name": "customers_ok", "rejected_name": "dupes",
                                                       "max_failure_pct": 100}},
         ]}
    r.update(over)
    return r


def test_a_recipe_composes_into_one_notebook_in_step_order():
    nb = fr.compose(_recipe())
    assert [c["type"] for c in nb["cells"]] == ["markdown"] + ["markdown", "code"] * 3
    intro = nb["cells"][0]["source"]
    assert intro.startswith("# Clean customers") and "`customers`" in intro and "emails compare in lower case" in intro
    assert "polars>=1.20" in nb["dependencies"]
    markers = [fb.read_marker(c["source"]) for c in nb["cells"] if c["type"] == "code"]
    assert [m["id"] for m in markers] == ["cleansing.standardize_text", "quality.required_fields", "quality.unique_key"]
    assert nb["warnings"] == ["Step 3 replaces dq_metrics, which step 2 made. Give its output another name."]


@pytest.mark.parametrize("engine", ["polars", "duckdb"])
def test_the_composed_notebook_runs_top_to_bottom(engine):
    eng = verify.engine(engine)
    ns = {**eng.namespace(), "customers": eng.frame({"columns": {"id": "int", "email": "string"},
                                                      "rows": [[1, " A@x.com"], [2, "a@x.com "], [3, None], [4, "b@x.com"]]})}
    nb = fr.compose(_recipe(engine))
    for cell in nb["cells"]:
        if cell["type"] == "code":
            exec(compile(cell["source"], "<recipe>", "exec"), ns)  # noqa: S102 - our own generated code
    cols, rows = eng.table(ns["customers_ok"])
    assert rows == [(4, "b@x.com")]  # 3 has no email; 1 and 2 are the same email once standardized
    assert sorted(r[:2] for r in eng.table(ns["dupes"])[1]) == [(1, "a@x.com"), (2, "a@x.com")]


def test_every_problem_is_listed_by_step_and_nothing_is_written():
    bad = _recipe(steps=[
        {"block": "quality.required_fields", "config": {"source": "orders", "columns": ["id"]}},  # orders isn't made
        {"block": "no.such_block", "config": {}},
        {"block": "quality.unique_key", "config": {"keys": []}, "extra": 1},
        "not a step",
    ])
    with pytest.raises(fr.RecipeError) as e:
        fr.compose(bad)
    p = e.value.problems
    assert "reads orders" in p["step 1"][0]
    assert "no.such_block" in p["step 2"][0]
    assert any("Unknown field" in x for x in p["step 3"]) and any(x.startswith("keys:") for x in p["step 3"])
    assert "block id" in p["step 4"][0]


@pytest.mark.parametrize("change,word", [
    ({"schema": "x"}, "schema"), ({"engine": "spark"}, "engine"), ({"steps": []}, "steps"),
    ({"steps": [{}] * (fr.MAX_STEPS + 1)}, "at most"), ({"inputs": ["not a name"]}, "inputs"),
    ({"name": ""}, "name"), ({"surprise": 1}, "Unknown field"),
])
def test_the_recipe_itself_is_checked_first(change, word):
    with pytest.raises(fr.RecipeError) as e:
        fr.compose(_recipe(**change))
    assert word in " ".join(e.value.problems["recipe"])
    with pytest.raises(fr.RecipeError):
        fr.compose(["not", "an", "object"])


def test_a_notebook_reads_back_as_the_same_recipe():
    nb = fr.compose(_recipe("duckdb"))
    back = fr.from_notebook(nb["cells"] + [{"type": "code", "source": "print(1)"}], "Clean customers")
    assert back["engine"] == "duckdb" and [s["block"] for s in back["steps"]] == [s["block"] for s in _recipe()["steps"]]
    back["inputs"] = ["customers"]
    again = fr.compose(back)
    assert [c["source"] for c in again["cells"][1:]] == [c["source"] for c in nb["cells"][1:]]
    with pytest.raises(ValueError, match="no cells"):
        fr.from_notebook([{"type": "code", "source": "x = 1"}], "x")


def test_cli_compose_prints_code_or_writes_a_new_notebook(tmp_path, capsys):
    path = tmp_path / "recipe.json"
    path.write_text(json.dumps(_recipe()), encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        cli.main(["blocks", "compose", str(path), "--engine", "pyspark"])
    out = capsys.readouterr().out
    assert e.value.code == 0 and "Note: Step 3 replaces dq_metrics" in out and "engine=pyspark" in out
    target = tmp_path / "clean.ipynb"
    with pytest.raises(SystemExit) as e:
        cli.main(["blocks", "compose", str(path), "--out", str(target)])
    assert e.value.code == 0 and "3 steps" in capsys.readouterr().out
    ipynb = json.loads(target.read_text(encoding="utf-8"))
    assert [c["cell_type"] for c in ipynb["cells"]] == ["markdown"] + ["markdown", "code"] * 3
    with pytest.raises(SystemExit) as e:  # never overwrites
        cli.main(["blocks", "compose", str(path), "--out", str(target)])
    assert e.value.code == 2 and "already exists" in capsys.readouterr().out
    path.write_text(json.dumps(_recipe(steps=[{"block": "no.such", "config": {}}])), encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        cli.main(["blocks", "compose", str(path)])
    assert e.value.code == 1 and "step 1:" in capsys.readouterr().out
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        cli.main(["blocks", "compose", str(bad)])
    assert e.value.code == 2 and "isn't valid JSON" in capsys.readouterr().out
    with pytest.raises(SystemExit) as e:
        cli.main(["blocks", "compose", str(tmp_path / "missing.json")])
    assert e.value.code == 2 and "isn't a file" in capsys.readouterr().out


def _clobber_recipe(engine):
    # quality.profile's code keeps its own `rows` (Polars, PySpark) and cleansing.deduplicate's keeps its own
    # `rows` (DuckDB), so a recipe DataFrame called rows is at risk
    return _recipe(engine, inputs=["orders", "rows"], steps=[
        {"block": "quality.profile", "config": {"source": "orders"}},
        {"block": "cleansing.deduplicate", "config": {"source": "rows", "keys": ["id"], "order_column": "ts"}}])


@pytest.mark.parametrize("engine", ["polars", "pyspark"])
def test_a_step_that_would_replace_data_a_later_step_reads_is_refused(engine):
    with pytest.raises(fr.RecipeError) as e:
        fr.compose(_clobber_recipe(engine))
    assert e.value.problems == {"step 1": [
        ("Its code uses the name rows for its own work, so step 2 would read the wrong rows. "
        "Give the recipe's input rows another name.")]}
    renamed = _clobber_recipe(engine)
    renamed["inputs"] = ["orders", "lines"]
    renamed["steps"][1]["config"]["source"] = "lines"
    assert fr.compose(renamed)["warnings"] == []


def test_a_step_that_replaces_data_nothing_later_reads_gets_a_note():
    nb = fr.compose(_clobber_recipe("duckdb"))
    assert nb["warnings"] == [("Step 2's code uses the name rows for its own work, so after it rows no longer holds "
                              "the recipe's input.")]


def test_cli_compose_refuses_a_deeply_nested_file_plainly(tmp_path, capsys):
    deep = tmp_path / "deep.json"
    deep.write_text("[" * 100_000, encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        cli.main(["blocks", "compose", str(deep)])
    assert e.value.code == 2 and "isn't valid JSON" in capsys.readouterr().out


def test_a_later_step_cannot_read_a_name_a_dict_result_took():
    bad = _recipe(steps=[
        {"block": "quality.required_fields", "config": {"source": "customers", "columns": ["id"], "metrics_name": "customers",
                                                        "max_failure_pct": 100}},
        {"block": "quality.unique_key", "config": {"source": "customers", "keys": ["id"]}}])
    with pytest.raises(fr.RecipeError) as e:
        fr.compose(bad)
    assert e.value.problems == {"step 2": [
        "It reads customers, but step 1 put a result that isn't a DataFrame in that name. Give step 1's output another name."]}
    bad["steps"][0]["config"]["metrics_name"] = "customer_checks"
    fr.compose(bad)
