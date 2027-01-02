"""Forge Blocks: the spec every block meets, the template language's safety, code generation, the
recorded verification claims (re-run here), the asset library and the CLI."""

from __future__ import annotations

import ast
import importlib.util
import json
from importlib import resources

import pytest

from fabric_desktop import cli
from fabric_desktop import forge_blocks as fb
from fabric_desktop.forge_blocks import library, render, verify

BLOCK_IDS = [b["id"] for b in fb.catalog()]
LOCAL = {"polars": "local_polars", "duckdb": "local_duckdb", "pyspark": "local_spark"}


def _apache_spark() -> bool:
    if importlib.util.find_spec("pyspark") is None:
        return False
    try:
        verify.engine("pyspark")
    except verify.Unavailable:
        return False
    return True


# ---------- the spec ----------

def test_catalog_has_the_p0_blocks():
    assert {"quality.required_fields", "quality.accepted_values", "quality.unique_key", "cleansing.deduplicate",
            "cleansing.standardize_text", "keys.hash_key", "incremental.watermark_filter",
            "operations.row_count_reconcile"} <= set(BLOCK_IDS)


@pytest.mark.parametrize("block_id", BLOCK_IDS)
def test_every_block_meets_the_spec(block_id):
    d = fb.describe(block_id)
    for key in ("name", "description", "purpose", "learning_objectives", "inputs", "outputs", "parameters",
                "limitations", "performance", "security", "owner", "license", "error_handling", "expected_results"):
        assert d[key], key
    assert set(d["implementations"]) == {"polars", "duckdb", "pyspark"}
    assert len(fb.get(block_id).data["tests"]) >= 2
    # the example configuration is valid and generates on every engine
    for engine in d["implementations"]:
        fb.generate(block_id, d["example"]["config"], engine)


@pytest.mark.parametrize("block_id", BLOCK_IDS)
def test_every_parameter_named_in_outputs_exists(block_id):
    names = {p["name"] for p in fb.get(block_id).params}
    for out in fb.get(block_id).data["outputs"]:
        assert out["name"] in names, f"output {out['name']} should be a parameter (the variable name)"


def test_search_and_category():
    assert [b["id"] for b in fb.search("hash")] == ["keys.hash_key"]
    assert {b["id"] for b in fb.search("", "quality")} == {
        "quality.required_fields", "quality.accepted_values", "quality.unique_key", "quality.outliers", "quality.totals_reconcile",
        "quality.profile", "quality.range_check", "quality.pattern_check", "quality.referential_integrity",
        "quality.freshness", "quality.schema_check", "quality.quality_score"}
    assert fb.search("no such words anywhere") == []
    with pytest.raises(KeyError):
        fb.get("nope.nope")


# ---------- template language ----------

@pytest.mark.parametrize("bad", ["{{ x }}", "{{ x|eval }}", "{% include x %}", "{% for a in b %}", "{% endif %}",
                                 "{% if x %}{% else %}{% else %}{% endif %}", "{{ x.y|py }}", "{{ x()|py }}"])
def test_template_language_refuses(bad):
    with pytest.raises(render.TemplateError):
        render.parse(bad)


def test_template_language_renders():
    nodes = render.parse('{% for c in cols sep ", " %}{{c|sql_ident}}{% endfor %}|{% if flag %}Y{% else %}N{% endif %}'
                         '|{% if mode == "a" %}A{% endif %}|{{ n|num }}|{{ m|option }}|{% pystr %}x {{s|sql_str}}{% endpystr %}')
    out = render.render(nodes, {"cols": ['a"b', "c"], "flag": False, "mode": "a", "n": 2.5, "m": "warn", "s": "it's"},
                        {"m": ["warn", "error"]})
    assert out == '"a""b", "c"|N|A|2.5|warn|"""x \'it\'\'s\'"""'
    with pytest.raises(render.RenderError):
        render.render(render.parse("{{ m|option }}"), {"m": "drop table"}, {"m": ["warn"]})


@pytest.mark.parametrize("value", ['say """hi', "back\\slash", 'ends with "', "tab\there"])
def test_pystr_always_reads_back(value):
    literal = render.py_string(value)
    assert ast.literal_eval(literal) == value


@pytest.mark.parametrize("filt,value", [("py_ident", "class"), ("py_ident", "a b"), ("py_ident", "1a"),
                                        ("sql_ident", "a\nb"), ("sql_str", "a\x00"), ("num", "1"), ("num", float("nan")),
                                        ("num", True), ("py", object())])
def test_filters_refuse(filt, value):
    with pytest.raises(render.RenderError):
        render.FILTERS[filt](value)


def test_identifier_and_string_quoting():
    assert render.FILTERS["sql_ident"]('a"b') == '"a""b"'
    assert render.FILTERS["spark_ident"]("a`b") == "`a``b`"
    assert render.FILTERS["sql_str"]("it's") == "'it''s'"
    assert render.FILTERS["spark_str"]("it's \\") == "'it\\'s \\\\'"


# ---------- configuration ----------

def test_configure_fills_defaults_and_reports_every_problem():
    full, errors = fb.configure("quality.required_fields", {"columns": ["a"]})
    assert not errors and full["source"] == "df" and full["severity"] == "error" and full["max_failure_pct"] == 0
    _, errors = fb.configure("quality.required_fields", {"columns": [], "max_failure_pct": 101, "severity": "loud",
                                                         "source": "import", "extra": 1})
    assert set(errors) == {"columns", "max_failure_pct", "severity", "source", ""}
    _, errors = fb.configure("quality.required_fields", {"columns": ["a\nb"]})
    assert "columns" in errors
    _, errors = fb.configure("quality.required_fields", {"columns": ["a", "a"]})
    assert "columns" in errors
    _, errors = fb.configure("quality.required_fields", {"columns": ["zzz"]}, columns=["a", "b"])
    assert errors["columns"] == ["There's no column 'zzz' in the data."]
    _, errors = fb.configure("quality.required_fields", {})
    assert errors["columns"] == ["This is required."]


def test_generate_refuses_bad_configuration_and_unknown_engine():
    with pytest.raises(ValueError, match="columns"):
        fb.generate("quality.required_fields", {"columns": []}, "polars")
    with pytest.raises(ValueError, match="has no"):
        fb.generate("quality.required_fields", {"columns": ["a"]}, "snowpark")


HOSTILE = ['x"); __import__("os").system("x"); ("', "a'''b", 'a"""b', "a\\nb", "{x}", "`c`", "a.b c", "it's"]


@pytest.mark.parametrize("block_id", BLOCK_IDS)
@pytest.mark.parametrize("engine", ["polars", "duckdb", "pyspark"])
def test_hostile_names_stay_data(block_id, engine):
    """Every text value a person can type ends up inside a literal: the code parses, and the only calls
    are the template's own (no __import__, exec, eval, system, open)."""
    b = fb.get(block_id)
    config = dict(b.data["example"]["config"])
    for p in b.params:
        if p["type"] == "column":
            config[p["name"]] = HOSTILE[0]
        elif p["type"] == "columns":
            config[p["name"]] = HOSTILE[:4] if p["name"] != "columns" or block_id != "keys.hash_key" else HOSTILE[:2]
        elif p["type"] == "texts":
            config[p["name"]] = HOSTILE
        elif p["type"] == "text":
            config[p["name"]] = HOSTILE[1]
    code = fb.generate(block_id, config, engine)["code"]
    tree = ast.parse(code)
    called = {getattr(n.func, "id", getattr(n.func, "attr", "")) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    assert not called & {"__import__", "exec", "eval", "system", "open", "compile"}
    assert fb.read_marker(code)["config"] == fb.configure(block_id, config)[0]


@pytest.mark.parametrize("block_id", BLOCK_IDS)
@pytest.mark.parametrize("engine", ["polars", "duckdb", "pyspark"])
def test_generated_code_is_portable(block_id, engine):
    """No KratosForge import, no credentials, and only the engine's own package (plus stdlib)."""
    gen = fb.generate(block_id, fb.get(block_id).data["example"]["config"], engine)
    tree = ast.parse(gen["code"])
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert imported <= {engine, "hashlib", "datetime", "time", "re", "random", "getpass", "builtins"}, imported
    lowered = gen["code"].lower()
    for word in ("fabric_desktop", "kratosforge import", "password", "secret", "token", "notebookutils", "dbutils"):
        assert word not in lowered.split("\n", 2)[2], word
    assert gen["cells"][0]["type"] == "markdown" and gen["cells"][1]["source"] == gen["code"]


def test_marker_round_trip_and_tampering():
    gen = fb.generate("keys.hash_key", {"columns": ["a", "b"]}, "duckdb")
    m = fb.read_marker(gen["code"])
    assert m == {"id": "keys.hash_key", "version": gen["version"], "engine": "duckdb", "config": gen["config"]}
    assert fb.read_marker("print(1)") is None
    assert fb.read_marker("# kratosforge:block id=x version=1 engine=y config=[1]") is None


# ---------- verification: every recorded claim is re-run ----------

def _claims():
    data = json.loads((resources.files("fabric_desktop.forge_blocks") / "verification.json").read_text(encoding="utf-8"))
    for key, engines in data["results"].items():
        for engine, runtimes in engines.items():
            for runtime in runtimes:
                yield key, engine, runtime


@pytest.mark.parametrize("key,engine,runtime", list(_claims()))
def test_recorded_claims_still_pass(key, engine, runtime):
    block_id, version = key.split("@")
    assert fb.get(block_id).version == version, f"{key} is recorded but the block is now {fb.get(block_id).version}"
    assert runtime == LOCAL[engine], "only local runs can be recorded; cloud runs need a live-run record"
    if engine == "pyspark" and not _apache_spark():
        pytest.skip("Apache Spark isn't installed here; the claim was recorded on a machine with it")
    result = verify.verify(block_id, engine)
    assert not result["failures"], result["failures"]


@pytest.mark.parametrize("block_id", BLOCK_IDS)
def test_no_block_ships_untested(block_id):
    compat = fb.compatibility(block_id)
    for engine in ("polars", "duckdb", "pyspark"):
        assert compat[engine][LOCAL[engine]]["status"] == "verified", f"{block_id} {engine}: run blocks verify --record"
    for rows in compat.values():
        for runtime, row in rows.items():
            if fb.RUNTIMES[runtime]["cloud"]:
                assert row["status"] != "verified", "no cloud run has been recorded"


@pytest.mark.parametrize("block_id", BLOCK_IDS)
def test_every_block_says_how_it_carries_to_each_platform(block_id):
    p = fb.portability(block_id)
    assert set(p) == set(fb.PLATFORMS)
    for plat, slot in p.items():
        assert slot["runtimes"], f"{block_id} has no {plat} runtime"
        assert set(slot["engines"]) == set(fb.get(block_id).templates), f"{block_id} {plat} misses an engine"
        assert all(r["platform"] == plat for r in slot["runtimes"])
        if plat != "this_pc":
            assert slot["status"] != "verified", "no cloud run has been recorded"
    assert p["this_pc"]["status"] == "verified"


def test_platform_status_is_its_best_runtime():
    p = fb.portability("incremental.watermark_filter")
    assert p["this_pc"]["engines"] == {"polars": "verified", "duckdb": "verified", "pyspark": "verified"}
    assert p["snowflake"]["engines"] == {"polars": "unverified", "duckdb": "unverified", "pyspark": "unverified"}
    rows = {r["runtime"]: r for r in p["snowflake"]["runtimes"]}
    assert set(rows) == {"snowflake_python", "snowflake_spark"}
    assert "time zone" in rows["snowflake_spark"]["note"]  # the expected difference is still shown


@pytest.mark.parametrize("block_id", BLOCK_IDS)
def test_no_cloud_status_beats_unverified_without_a_recorded_run(block_id):
    b = fb.get(block_id)
    recorded = fb._verification().get(f"{b.id}@{b.version}", {})
    for engine, rows in fb.compatibility(block_id).items():
        for rt, row in rows.items():
            if fb.RUNTIMES[rt]["cloud"] and rt not in recorded.get(engine, {}):
                assert row["status"] in ("unverified", "unsupported"), (block_id, engine, rt)


def test_a_stated_difference_shows_as_partial_once_a_run_is_recorded(monkeypatch):
    b = fb.get("incremental.watermark_filter")
    run = {"status": "verified", "tests": 1, "engine_version": "Spark", "date": "2026-12-19"}
    monkeypatch.setattr(fb, "_verification", lambda: {f"{b.id}@{b.version}": {"pyspark": {"fabric_spark": run}}})
    row = fb.compatibility(b.id)["pyspark"]["fabric_spark"]
    assert row["status"] == "partial" and "time zone" in row["note"]


def test_unlisted_runtimes_show_as_unverified_not_missing():
    for engine, rows in fb.compatibility("quality.unique_key").items():
        want = {rt for rt, r in fb.RUNTIMES.items() if engine in r["engine"].split("|")}
        assert set(rows) == want
        assert all(rows[rt]["status"] == "unverified" for rt in rows if fb.RUNTIMES[rt]["cloud"])


def test_matrix_has_one_row_per_block_and_every_platform():
    rows = fb.matrix()
    assert [r["id"] for r in rows] == [b["id"] for b in fb.catalog()]
    for r in rows:
        assert all(r[plat] in fb.STATUSES for plat in fb.PLATFORMS)


def test_blocks_matrix_cli(capsys):
    from fabric_desktop import cli

    def run(*argv):
        with pytest.raises(SystemExit) as e:
            cli.main(["blocks", "matrix", *argv])
        assert e.value.code == 0
        return capsys.readouterr().out

    out = run()
    assert "Snowflake" in out and "Databricks" in out and "Microsoft Fabric" in out
    assert len(json.loads(run("--json"))) == len(BLOCK_IDS)
    assert set(json.loads(run("quality.unique_key"))) == set(fb.PLATFORMS)


def test_record_merges_and_drops_red_runs():
    green = {"block": "b.x", "version": "1.0.0", "engine": "polars", "runtime": "local_polars", "tests": 2,
             "engine_version": "polars 9", "failures": {}}
    out = verify.record([green], {}, "2026-12-09")
    assert out["results"]["b.x@1.0.0"]["polars"]["local_polars"]["status"] == "verified"
    out = verify.record([{**green, "failures": {"t": ["x"]}}], out, "2026-12-10")
    assert out["results"]["b.x@1.0.0"]["polars"] == {}


def test_verify_reports_a_wrong_expectation(monkeypatch):
    b = fb.get("quality.unique_key")
    test = json.loads(json.dumps(b.data["tests"][1]))
    test["expect"]["values"]["dq_metrics"]["failed"] = 99
    problems = verify.run_test("quality.unique_key", test, verify.engine("polars"))
    assert problems and "failed" in problems[0]


def test_hash_key_matches_across_local_engines():
    """The point of the block: the same key text and hash on Polars and DuckDB (Spark in the recorded run)."""
    spec = {"columns": {"a": "string", "b": "int"}, "rows": [[" Zoë|x ", 1], ["A", 22], ["", 3]]}
    results = {}
    for engine in ("polars", "duckdb"):
        eng = verify.engine(engine)
        ns = {"df": eng.frame(spec)}
        exec(fb.generate("keys.hash_key", {"columns": ["a", "b"], "keep_text": True}, engine)["code"], ns)  # noqa: S102
        results[engine] = sorted(eng.table(ns["keyed_df"])[1], key=repr)
    assert results["polars"] == results["duckdb"]


# ---------- library ----------

def _asset(name="Customer key"):
    return library.from_generated(fb.generate("keys.hash_key", {"columns": ["a"]}, "polars"), name, academy="keys-hash-key")


def test_save_versions_and_conflicts(tmp_path):
    a = library.save(tmp_path, _asset())
    assert a["version"] == 1 and (tmp_path / f"{a['id']}.json").exists()
    a2 = library.save(tmp_path, {**a, "name": "Renamed"}, base_version=1)
    assert a2["version"] == 2 and a2["history"][0]["version"] == 1 and a2["created"] == a["created"]
    with pytest.raises(library.Conflict):
        library.save(tmp_path, {**a, "name": "Stale"}, base_version=1)
    with pytest.raises(library.Conflict):
        library.save(tmp_path, {**a, "name": "No base"})
    other = _asset("Other")
    with pytest.raises(library.Conflict):
        library.save(tmp_path, other, base_version=3)


def test_history_is_capped(tmp_path):
    a = library.save(tmp_path, _asset())
    for _ in range(library.MAX_HISTORY + 3):
        a = library.save(tmp_path, a, base_version=a["version"])
    assert len(library.load(tmp_path, a["id"])["history"]) == library.MAX_HISTORY


def test_status_customized_and_upgrade(tmp_path, monkeypatch):
    a = library.save(tmp_path, _asset())
    assert library.status(a) == {"customized": False, "upgrade_available": False, "latest_version": "1.0.0"}
    a["cells"][1]["source"] += "\n# my change\n"
    a = library.save(tmp_path, a, base_version=1)
    assert library.status(a)["customized"] is True
    a["source"]["version"] = "0.9.0"
    st = library.status(a)
    assert st["upgrade_available"] is True and st["customized"] is None


def test_list_search_favorite_and_damaged(tmp_path):
    a = library.save(tmp_path, _asset("Customer key"))
    library.save(tmp_path, library.new_asset("Notes", [{"type": "markdown", "source": "# hi"}], tags=["Docs"]))
    (tmp_path / ("0" * 32 + ".json")).write_text("{not json", encoding="utf-8")
    (tmp_path / "not-an-id.json").write_text("{}", encoding="utf-8")
    names = {x["name"] for x in library.list_assets(tmp_path)}
    assert names == {"Customer key", "Notes", "0" * 32 + ".json"}
    assert [x["name"] for x in library.list_assets(tmp_path, "customer")] == ["Customer key"]
    assert [x["name"] for x in library.list_assets(tmp_path, tag="docs")] == ["Notes"]
    library.set_favorite(tmp_path, a["id"], True)
    assert [x["name"] for x in library.list_assets(tmp_path, favorites=True)] == ["Customer key"]
    assert library.list_assets(tmp_path / "missing") == []


def test_one_listing_reads_a_bounded_amount(tmp_path, monkeypatch):
    for n in range(3):
        library.save(tmp_path, _asset(f"Key {n}"))
    sizes = sorted(p.stat().st_size for p in tmp_path.glob("*.json"))
    monkeypatch.setattr(library, "MAX_LIST_BYTES", sizes[0] + sizes[1])
    listed = library.list_assets(tmp_path)
    assert len(listed) == 3 and sum(1 for a in listed if a.get("unread")) == 1
    assert len(library.list_assets(tmp_path, "key")) == 2


def test_cli_library_names_unread_files(tmp_path, monkeypatch, capsys):
    from fabric_desktop import cli
    for n in range(2):
        library.save(tmp_path, _asset(f"Key {n}"))
    monkeypatch.setattr(library, "MAX_LIST_BYTES", min(p.stat().st_size for p in tmp_path.glob("*.json")))
    with pytest.raises(SystemExit) as e:
        cli.main(["blocks", "library", str(tmp_path)])
    assert e.value.code == 0
    out = capsys.readouterr().out
    assert "not read (listing size limit)" in out and "vNone" not in out


def test_an_oversized_file_costs_no_budget(tmp_path, monkeypatch):
    kept = library.save(tmp_path, _asset("Key"))
    with open(tmp_path / ("0" * 32 + ".json"), "wb") as f:  # sorts first; sparse, so cheap to make
        f.truncate(library.MAX_FILE + 1)
    monkeypatch.setattr(library, "MAX_LIST_BYTES", library.MAX_FILE)
    listed = {a["id"]: a for a in library.list_assets(tmp_path)}
    assert listed["0" * 32].get("damaged") and listed[kept["id"]]["name"] == "Key"


def test_ids_cant_reach_other_folders(tmp_path):
    for bad in ("../x", "..", "a" * 31, "A" * 32, "x.json"):
        with pytest.raises(ValueError):
            library.load(tmp_path, bad)
    with pytest.raises(ValueError):
        library.save(tmp_path, {**_asset(), "id": "../../evil"})


def test_import_is_untrusted_with_a_new_id(tmp_path):
    a = library.save(tmp_path, _asset())
    text = library.export_text(library.load(tmp_path, a["id"]))
    assert "history" not in json.loads(text)
    imported = library.import_text(text)
    assert imported["id"] != a["id"] and imported["trusted"] is False and imported["origin"] == "imported"
    saved = library.save(tmp_path, imported)
    assert saved["trusted"] is False
    again = library.save(tmp_path, saved, base_version=1)
    assert again["trusted"] is False and again["origin"] == "imported"


@pytest.mark.parametrize("text,match", [
    ("[]", "Forge asset"), ("{bad", "JSON"), (json.dumps({"schema": library.SCHEMA, "name": "x", "cells": []}), "at least one cell"),
    (json.dumps({"schema": library.SCHEMA, "name": "x\ny", "cells": [{"type": "code", "source": "1"}]}), "one line"),
    (json.dumps({"schema": library.SCHEMA, "name": "x", "cells": [{"type": "raw", "source": "1"}]}), "type"),
])
def test_import_refuses(text, match):
    with pytest.raises(ValueError, match=match):
        library.import_text(text)


def test_import_flags_bad_block_configuration_and_unknown_blocks():
    doc = {"schema": library.SCHEMA, "name": "x", "cells": [{"type": "code", "source": "1"}],
           "source": {"block": "keys.hash_key", "version": "1.0.0", "engine": "polars", "config": {"columns": "not a list"}}}
    assert "columns" in library.import_text(json.dumps(doc))["source"]["config_problems"]
    doc["source"]["block"] = "someone.elses"
    a = library.import_text(json.dumps(doc))
    assert a["source"]["unknown_block"] is True and library.status(a)["customized"] is None


def test_import_keeps_only_known_cell_metadata():
    doc = {"schema": library.SCHEMA, "name": "x", "cells": [{"type": "code", "source": "1",
                                                              "meta": {"forge_block": {"id": "a", "evil": 1}, "run_on_open": True}}]}
    assert library.import_text(json.dumps(doc))["cells"][0]["meta"] == {"forge_block": {"id": "a"}}


def test_clone_to_another_library(tmp_path):
    a = library.save(tmp_path / "personal", _asset())
    c = library.clone(tmp_path / "personal", a["id"], "Team key", to_folder=tmp_path / "project")
    assert c["id"] != a["id"] and c["version"] == 1 and library.load(tmp_path / "project", c["id"])["name"] == "Team key"


# ---------- CLI ----------

def test_cli_list_generate_save_library(tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["blocks", "list", "--search", "watermark"])
    assert e.value.code == 0 and "incremental.watermark_filter" in capsys.readouterr().out
    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps({"keys": ["id"]}), encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        cli.main(["blocks", "generate", "quality.unique_key", "--engine", "pyspark", "--config", f"@{cfg}"])
    out = capsys.readouterr().out
    assert e.value.code == 0 and out.startswith(fb.MARKER) and "Window.partitionBy" in out
    with pytest.raises(SystemExit) as e:
        cli.main(["blocks", "save", "quality.unique_key", "--engine", "duckdb", "--config", '{"keys": ["id"]}',
                  "--name", "Order grain", "--folder", str(tmp_path / "lib")])
    assert e.value.code == 0
    with pytest.raises(SystemExit) as e:
        cli.main(["blocks", "library", str(tmp_path / "lib")])
    assert "Order grain" in capsys.readouterr().out
    with pytest.raises(SystemExit) as e:
        cli.main(["blocks", "generate", "quality.unique_key", "--engine", "polars", "--config", '{"keys": []}'])
    assert e.value.code == 2 and "keys" in capsys.readouterr().out


def test_cli_verify_one_block(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["blocks", "verify", "cleansing.standardize_text", "--engine", "polars"])
    assert e.value.code == 0 and "ok   cleansing.standardize_text polars" in capsys.readouterr().out


def test_blocks_ship_in_the_engine_package():
    import tomllib
    from pathlib import Path
    data = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8"))
    assert data["tool"]["setuptools"]["package-data"]["fabric_desktop.forge_blocks"] == [
        "verification.json", "blocks/*/block.json", "blocks/*/*.tmpl"]


def _raw(**over):
    base = {"schema": library.SCHEMA, "id": "ID", "version": 1, "kind": "cells", "name": "x",
            "cells": [{"type": "code", "source": "1"}]}
    return json.dumps({**base, **over})


@pytest.mark.parametrize("bad", [
    "[" * 100000 + "]" * 100000,                        # nested too deep for json
    '"just text"',
    _raw(source="x"),
    _raw(name=7),
    _raw(kind="block", source={"block": ["x"], "version": "1", "engine": "polars", "config": {}}),
    _raw(version="1"),
    _raw(tags="a"),
    _raw(history="no"),
])
def test_one_damaged_file_never_breaks_the_library(tmp_path, bad):
    good = library.save(tmp_path, _asset("Good one"))
    bad_id = "f" * 32
    (tmp_path / f"{bad_id}.json").write_text(bad.replace("ID", bad_id), encoding="utf-8")
    listed = library.list_assets(tmp_path)
    assert {x["id"] for x in listed} == {good["id"], bad_id}
    assert next(x for x in listed if x["id"] == bad_id)["damaged"] is True
    assert [x["name"] for x in library.list_assets(tmp_path, "good")] == ["Good one"]
    with pytest.raises(ValueError):
        library.load(tmp_path, bad_id)


def test_status_survives_odd_sources():
    assert library.status({"source": {"block": ["x"], "config": {}}})["customized"] is None
    a = library.from_generated(fb.generate("keys.hash_key", {"source": "df", "columns": ["id"]}, "polars"), "k")
    a["cells"] = "not a list"
    assert library.status(a)["customized"] is None


def test_trust_is_never_taken_from_the_file(tmp_path):
    spoof = library.new_asset("Looks safe", [{"type": "code", "source": "import os"}])
    spoof.update(version=1, trusted=True, origin="personal")
    (tmp_path / f"{spoof['id']}.json").write_text(json.dumps(spoof), encoding="utf-8")
    # A project library (the default): nothing in it is trusted, whatever the file says.
    assert library.load(tmp_path, spoof["id"])["trusted"] is False
    assert library.list_assets(tmp_path)[0]["trusted"] is False
    # Copying it into the personal library doesn't launder it.
    personal = tmp_path / "personal"
    copy = library.clone(tmp_path, spoof["id"], "Copy", to_folder=personal)
    assert library.load(personal, copy["id"], personal=True)["trusted"] is False
    # Saving or favoriting keeps the stored flag; only the personal library reports it.
    mine = library.save(personal, _asset("Mine"))
    library.set_favorite(personal, mine["id"], True)
    assert library.load(personal, mine["id"], personal=True)["trusted"] is True
    assert library.load(personal, mine["id"])["trusted"] is False
    # An imported asset stays untrusted even in the personal library, even if its file is edited.
    imp = library.save(personal, library.import_text(library.export_text(mine)))
    path = personal / f"{imp['id']}.json"
    path.write_text(path.read_text(encoding="utf-8").replace('"trusted": false', '"trusted": true'), encoding="utf-8")
    assert library.load(personal, imp["id"], personal=True)["trusted"] is False


def test_links_are_not_followed(tmp_path):
    outside = tmp_path / "outside"
    a = library.save(outside, _asset("Elsewhere"))
    lib = tmp_path / "lib"
    lib.mkdir()
    link = lib / f"{a['id']}.json"
    try:
        link.symlink_to(outside / f"{a['id']}.json")
    except OSError:
        pytest.skip("symlinks need a privilege on this system")
    listed = library.list_assets(lib)
    assert len(listed) == 1 and listed[0].get("damaged") is True
    with pytest.raises(ValueError):
        library.load(lib, a["id"])
    with pytest.raises(ValueError):
        library.save(lib, library.load(outside, a["id"]), base_version=1)


def test_a_result_name_the_code_uses_itself_is_refused():
    # deduplicate's DuckDB code keeps its own `ranked` and reads it after the result would be written,
    # Polars reads its own `keys` after the data would be replaced, and a result named after an import
    # would hide the module from later cells. Every engine is checked, so switching keeps working.
    b = fb.get("cleansing.deduplicate")
    cfg = dict(b.data["example"]["config"])
    for setting, name in (("output_name", "ranked"), ("source", "keys"), ("output_name", "duckdb"), ("output_name", "pl")):
        for engine in b.templates:
            with pytest.raises(ValueError, match=f"uses the name '{name}' for its own work"):
                fb.generate(b.id, {**cfg, setting: name}, engine)
    with pytest.raises(ValueError, match="already uses the name 'same'"):
        fb.generate(b.id, {**cfg, "output_name": "same", "removed_name": "same"}, "polars")
    # a name the code only used before your result is written is fine
    assert fb.generate(b.id, {**cfg, "output_name": "keys"}, "duckdb")["code"]
    assert fb.generate(b.id, {**cfg, "output_name": "customers_clean"}, "duckdb")["code"]
    # a result may take its own input's name (orders = dedupe(orders)) when nothing reads the input after
    for engine in b.templates:
        assert fb.generate(b.id, {**cfg, "source": "orders", "output_name": "orders"}, engine)["code"]


def test_a_data_name_a_helper_uses_for_its_own_variable_is_refused():
    # required_fields' Polars helper has its own `value`, so data named value would be hidden inside it
    b = fb.get("quality.required_fields")
    with pytest.raises(ValueError, match="uses the name 'value' for its own work"):
        fb.generate(b.id, {**b.data["example"]["config"], "source": "value"}, "polars")


def test_every_block_example_and_default_names_pass_the_name_check():
    for item in fb.catalog():
        b = fb.get(item["id"])
        for engine in b.templates:
            fb.generate(b.id, b.data.get("example", {}).get("config", {}), engine)


# ---------- operations blocks that run a step function you name ----------

def _flaky(failures, error=ConnectionResetError):
    """A step that fails ``failures`` times with ``error`` and then returns its input's row count."""
    calls = []

    def step(df):
        calls.append(1)
        if len(calls) <= failures:
            raise error(f"attempt {len(calls)} failed")
        return df.height if hasattr(df, "height") else len(df.fetchall())
    return step, calls


@pytest.mark.parametrize("engine", ["polars", "duckdb"])
def test_retry_recovers_after_named_errors_with_growing_waits(engine):
    eng = verify.engine(engine)
    step, calls = _flaky(2)
    ns = {"df": eng.frame({"columns": {"id": "int"}, "rows": [[1], [2], [3]]}), "fetch": step}
    config = {"step": "fetch", "retry_on": ["ConnectionError"], "max_attempts": 4, "backoff_seconds": 0.01, "backoff_factor": 2}
    exec(fb.generate("operations.retry", config, engine)["code"], ns)  # noqa: S102 - our own generated code
    assert ns["result_df"] == 3 and len(calls) == 3
    log = ns["retry_log"]
    assert log["attempts"] == 3 and log["succeeded"] is True and log["waits"] == [0.01, 0.02]
    assert [e["error_class"] for e in log["errors"]] == ["ConnectionResetError", "ConnectionResetError"]


def test_retry_gives_up_after_the_last_attempt_and_records_each():
    step, calls = _flaky(5, TimeoutError)
    ns = {"df": verify.engine("polars").frame({"columns": {"id": "int"}, "rows": [[1]]}), "fetch": step}
    config = {"step": "fetch", "retry_on": ["TimeoutError"], "max_attempts": 3, "backoff_seconds": 0}
    with pytest.raises(TimeoutError, match="attempt 3 failed"):
        exec(fb.generate("operations.retry", config, "polars")["code"], ns)  # noqa: S102
    assert len(calls) == 3 and ns["retry_log"]["attempts"] == 3 and ns["retry_log"]["succeeded"] is False


def test_error_handling_raises_the_steps_own_exception():
    step, _ = _flaky(1, KeyError)
    ns = {"df": verify.engine("polars").frame({"columns": {"id": "int"}, "rows": [[1]]}), "load": step}
    with pytest.raises(KeyError, match="attempt 1 failed"):
        exec(fb.generate("operations.error_handling", {"step": "load"}, "polars")["code"], ns)  # noqa: S102
    assert ns["step_error"]["error_class"] == "KeyError" and ns["result_df"] is None


def test_step_stand_ins_are_fixed_and_fresh_per_test():
    flaky = verify._step("flaky")
    with pytest.raises(ConnectionResetError):
        flaky(1)
    assert flaky(1) == 1 and verify._step("flaky") is not flaky
    with pytest.raises(TypeError, match="on purpose"):
        verify._step("fails")(1)
    with pytest.raises(ValueError, match="unknown test step"):
        verify._step("print")


@pytest.mark.parametrize("engine", ["polars", "duckdb", "pyspark"])
def test_synthetic_data_types_each_column_by_its_kind_even_when_all_missing(engine):
    """Every engine types a synthetic column by its kind, not by its values: with every value missing,
    DuckDB used to make text, flag and date columns INTEGER (the type of a bare NULL)."""
    if engine == "pyspark" and not _apache_spark():
        pytest.skip("Apache Spark isn't installed here")
    columns = ["id: id", "n: int 1..9", "x: float 0..1", "s: text 3", "c: choice a|b", "b: bool", "d: date 2026-01-01..2026-12-31",
               "t: timestamp 2026-01-01T00:00:00..2026-01-02T00:00:00", "a b: int 1..2", 'q"uote: text 2']
    kinds = {"id": "int", "n": "int", "x": "float", "s": "text", "c": "text", "b": "bool", "d": "date", "t": "ts", "a b": "int", 'q"uote': "text"}
    ns: dict = {}
    exec(fb.generate("operations.synthetic_data", {"columns": columns, "rows": 3, "null_pct": 100}, engine)["code"], ns)  # noqa: S102
    df = ns["synthetic_df"]
    if engine == "polars":
        got = {k: str(v) for k, v in df.schema.items()}
        types = {"int": "Int64", "float": "Float64", "text": "String", "bool": "Boolean", "date": "Date", "ts": "Datetime(time_unit='us', time_zone=None)"}
    elif engine == "duckdb":
        got = dict(zip(df.columns, map(str, df.types), strict=True))
        types = {"int": "BIGINT", "float": "DOUBLE", "text": "VARCHAR", "bool": "BOOLEAN", "date": "DATE", "ts": "TIMESTAMP"}
    else:
        got = {f.name: f.dataType.simpleString() for f in df.schema.fields}
        types = {"int": "bigint", "float": "double", "text": "string", "bool": "boolean", "date": "date", "ts": "timestamp_ntz"}
    assert list(got) == list(kinds)
    assert got == {n: types[k] for n, k in kinds.items()}
