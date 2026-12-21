"""Fuzz the files a metadata project is read from (meta/project.py: entity files, layers.toml,
exceptions.toml; meta/mesh.py: project.toml, product and link files), the Teams outbox's kept rows
(workloads/notify.py), X-ray's saved scan and its settings (xray_service.py), and the estate view's
cached files and prices (estate_service.py, capacity.py, costs.py).

Each case is a seeded mutation of a valid file: a value or a whole section of another type, a key
dropped or added, a value wrapped in a list, byte damage (a BOM, NUL bytes, UTF-16, a cut-off file),
deep nesting, NaN, huge numbers, duplicate keys, Windows device names and over-long names. Every case
must be read correctly or refused by name (a load error, a save-gate error, a ValueError naming the
file), never raise anything else. Stdlib random only, as in tests/settings_fuzz.py."""

from __future__ import annotations

import copy
import datetime as dt
import json
import logging
import math
import random
import sqlite3
import tomllib
from pathlib import Path
from typing import Any

import pytest

from fabric_desktop import capacity, costs
from fabric_desktop.meta import mesh
from fabric_desktop.meta import project as P
from fabric_desktop.meta.templates import init_project
from fabric_desktop.service import Service
from fabric_desktop.workloads import notify as N

from tests.settings_fuzz import mutations

DAY = dt.date(2026, 11, 11)
CASES = 120
ODD: list[Any] = [True, 0, -1, 1.5, 10 ** 30, 1e308, float("nan"), float("inf"), "", "x", "\x00", "é", [], [1, "a"],
                  ["a"], {}, {"a": {"b": [1]}}, [{}], [{"a": 1}], "nul", "con", "a.b", "a" * 300, "silver.orders",
                  "transforms.x:y"]
FIELDS = ["exists_in", "python", "dim", "as", "on", "entity", "reads", "custom", "adds", "keys", "columns", "mode",
          "watermark", "tracked", "surrogate_key", "rename", "files", "link", "table", "business_key", "name"]


@pytest.fixture(autouse=True)
def app_data(tmp_path, monkeypatch):
    """Settings and app data go to this test's folder, never the real one."""
    for var in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA"):
        monkeypatch.setenv(var, str(tmp_path / "home"))
    monkeypatch.setenv("ProgramData", str(tmp_path / "pd"))


@pytest.fixture
def proj(tmp_path):
    return init_project(tmp_path / "project", "3", "Chris", True)


# ---- seeded mutations of a parsed TOML file, written back as TOML

def _toml(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return "nan" if v != v else ("inf" if v == float("inf") else repr(v))
    if isinstance(v, int):
        return str(v)
    if isinstance(v, str):
        return json.dumps(v)
    if isinstance(v, list):
        return "[" + ", ".join(map(_toml, v)) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{json.dumps(k)} = {_toml(x)}" for k, x in v.items()) + "}"
    return json.dumps(str(v))  # a date: as text


def _dump(d: dict[str, Any]) -> str:
    return "".join(f"{json.dumps(k)} = {_toml(v)}\n" for k, v in d.items())


def _paths(d: Any, pre: tuple = ()) -> list[tuple]:
    out: list[tuple] = []
    items = d.items() if isinstance(d, dict) else enumerate(d) if isinstance(d, list) else ()
    for k, v in items:
        out += [pre + (k,), *_paths(v, pre + (k,))]
    return out


def _mutate(rnd: random.Random, spec: dict[str, Any], sections: list[str]) -> dict[str, Any]:
    s = copy.deepcopy(spec)
    for _ in range(rnd.randint(1, 3)):
        kind, odd = rnd.random(), copy.deepcopy(rnd.choice(ODD))
        if kind < 0.15:
            s[rnd.choice(sections)] = odd  # a whole section of another type
            continue
        paths = _paths(s)
        if not paths:
            continue
        path = rnd.choice(paths)
        parent = s
        for k in path[:-1]:
            parent = parent[k]
        if kind < 0.7:
            parent[path[-1]] = odd
        elif kind < 0.8 and isinstance(parent, dict):
            del parent[path[-1]]
        elif kind < 0.9:
            parent[path[-1]] = [parent[path[-1]]]
        elif isinstance(parent, dict):
            parent[rnd.choice(FIELDS)] = odd
    return s


def _toml_cases(text: str, seed: int, n: int, sections: list[str]) -> list[tuple[str, bytes]]:
    good = text.encode("utf-8")
    first_key = text.split("=")[0].strip()
    cases = [("bom", b"\xef\xbb\xbf" + good), ("utf16", text.encode("utf-16")), ("nul", good.replace(b"\n", b"\n\x00", 1)),
             ("cut", good[: len(good) // 2]), ("empty", b""), ("not utf-8", b"\xff\xfe" + good),
             ("duplicate key", good + f"\n{first_key} = 1\n".encode()), ("deep", b"a = " + b"[" * 3000 + b"]" * 3000),
             ("huge int", b"a = " + b"9" * 5000)]
    rnd = random.Random(seed)
    parsed = tomllib.loads(text)
    for i in range(n):
        cases.append((f"{seed}/{i}", _dump(_mutate(rnd, parsed, sections)).encode("utf-8")))
    return cases


def _opened(root: Path) -> P.Project | None:
    """The project, or None when it was refused with a ValueError naming the file at fault."""
    try:
        return P.Project(root)
    except ValueError as exc:  # tomllib's TOMLDecodeError and UnicodeDecodeError are ValueErrors too
        assert ".toml" in str(exc) or isinstance(exc, (tomllib.TOMLDecodeError, UnicodeDecodeError)), exc
        return None


def _read_everything(p: P.Project) -> None:
    errors = P.validate(p, DAY)
    assert all(isinstance(e, str) for e in errors)
    summary = p.summary(DAY)
    assert isinstance(summary["errors"], list)
    for e in p.entities.values():
        P.impact(p, e.name)
    P.run_order(p)


# ---- entity files

@pytest.mark.parametrize("seed", [1, 2])
def test_any_entity_file_is_loaded_or_named_in_the_save_gate(proj, seed):
    files = sorted(proj.entities_dir.glob("*.toml"))
    original = {f: f.read_text(encoding="utf-8") for f in files}
    rnd = random.Random(seed)
    for label, raw in _toml_cases(original[files[0]], seed, 0, []):
        files[0].write_bytes(raw)
        p = _opened(proj.root)
        assert p is not None, label
        _read_everything(p)
    files[0].write_text(original[files[0]], encoding="utf-8")
    sections = [*P.LOGIC_KEYS, "model", "catalog", "freshness", "objectives", "delta_features", "owner", "name"]
    for i in range(CASES):
        f = rnd.choice(files)
        f.write_text(_dump(_mutate(rnd, tomllib.loads(original[f]), sections)), encoding="utf-8")
        p = _opened(proj.root)
        assert p is not None, (seed, i, f.name)
        _read_everything(p)
        if f.stem not in p.entities:  # left out only with a load error that names its file
            assert any(e.startswith(f.name) for e in p.load_errors), (seed, i, f.name)
        f.write_text(original[f], encoding="utf-8")


@pytest.mark.parametrize("line, why", [
    ('source = "bronze.orders"', "[source] must be a table of settings"),
    ("source = 5", "[source] must be a table of settings"),
    ("load = []", "[load] must be a table of settings"),
    ('contract = "x"', "[contract] must be a table of settings"),
    ("derive = 3", "[[derive]] must be a list of tables"),
    ('derive = [{ expr = "a + 1" }]', "each [[derive]] needs column set to a name"),
    ('lookup = [{ dim = "gold.dim_customer" }]', "each [[lookup]] needs as set to a name"),
    ('check = [{ exists_in = "nodot" }]', "[[check]] exists_in names an entity and column"),
    ('keys = [1]', "[[keys]] must be a list of tables"),
    ('keys = [{ table = "customer", business_key = [{}] }]', "[[keys]] business_key names the source columns"),
    ("name = 5", "name must be text"),
])
def test_a_section_of_the_wrong_shape_is_a_load_error_not_a_crash(proj, line, why):
    path = proj.entities_dir / "silver.orders.toml"
    text = path.read_text(encoding="utf-8")
    key = line.split(" =")[0]
    kept = [ln for ln in text.splitlines() if not ln.startswith(f"{key} =")]
    head = next((i for i, ln in enumerate(kept) if ln.startswith("[")), len(kept))
    # The section's own [table] lines go too, so the line above is the only one that sets it.
    body, skip = [], False
    for ln in kept[head:]:
        if ln.startswith("["):
            skip = ln.strip("[] ").split(".")[0] == key
        if not skip:
            body.append(ln)
    path.write_text("\n".join([line, *kept[:head], *body]) + "\n", encoding="utf-8")
    proj.reload()
    errors = P.validate(proj, DAY)
    assert any(e.startswith("silver.orders.toml wasn't loaded, because ") and why in e for e in errors), errors


@pytest.mark.parametrize("line", ['watermark = ["modified_at"]', 'link = ["crm"]'])
def test_a_value_of_the_wrong_type_inside_a_section_is_a_load_error(proj, line):
    section = "[load]" if line.startswith("watermark") else "[source]"
    path = proj.entities_dir / "silver.orders.toml"
    text = path.read_text(encoding="utf-8")
    key = line.split(" =")[0]
    lines = [ln for ln in text.splitlines() if not ln.startswith(f"{key} =")]
    if section not in lines:
        lines.append(section)
    lines.insert(lines.index(section) + 1, line)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    proj.reload()
    errors = P.validate(proj, DAY)
    if key == "watermark":  # read, and named by validate's own watermark check
        assert 'silver.orders: load watermark takes one column name, like watermark = "modified_at"' in errors
    else:
        assert any(e.startswith("silver.orders.toml wasn't loaded") for e in errors)


def test_source_files_that_arent_one_pattern_are_a_save_gate_error(proj):
    path = proj.entities_dir / "bronze.orders.toml"
    text = path.read_text(encoding="utf-8")
    assert 'files = "landing/orders/*.csv"' in text
    path.write_text(text.replace('files = "landing/orders/*.csv"', 'files = ["a/*.csv", "b/*.csv"]'), encoding="utf-8")
    proj.reload()
    assert ('bronze.orders: source files and landing take one path pattern, like files = "landing/orders/*.csv"'
            in P.validate(proj, DAY))


def test_saving_an_entity_file_of_the_wrong_shape_is_refused_with_why(tmp_path):
    s = Service(root=tmp_path / "app")
    s.meta_init(str(tmp_path / "proj"), "3")
    with pytest.raises(ValueError, match=r"^Not saved, because \[source\] must be a table of settings"):
        s.meta_save_entity("silver.orders", 'name = "silver.orders"\nowner = "a"\nsource = "bronze.orders"\n')
    assert "silver.orders" in s._project().entities


@pytest.mark.parametrize("name", ["bronze.con", "bronze.NUL", "bronze.com1.orders", "bronze.lpt9", "aux.orders",
                                  "silver.con ", "silver.nul  .orders", "bronze.COM0", "bronze.lpt0", "bronze.com\u00b9",
                                  "bronze.LPT\u00b3", "bronze.clock$", "bronze.conin$"])
def test_an_entity_name_windows_keeps_for_a_device_is_refused(name):
    assert "Windows keeps for devices" in (P.entity_name_problem(name) or "")


@pytest.mark.parametrize("name", ["bronze.console", "bronze.com10", "bronze.nulls", "silver.lpt", "bronze.com"])
def test_an_entity_name_that_only_starts_like_a_device_is_fine(name):
    assert P.entity_name_problem(name) is None


def test_an_entity_name_too_long_for_a_file_name_is_refused():
    assert P.entity_name_problem("bronze." + "t" * P.MAX_ENTITY_NAME) .startswith("name can be at most")
    assert P.entity_name_problem("bronze." + "t" * 150) is None


# ---- layers.toml, exceptions.toml, environments.toml

@pytest.mark.parametrize("seed", [1])
def test_any_project_file_opens_the_project_or_names_the_file(proj, seed):
    (proj.root / "exceptions.toml").write_text(
        '[[exception]]\nentity = "silver.orders"\nrule = "owner"\nreason = "r"\napprover = "a"\nexpires = "2027-01-01"\n',
        encoding="utf-8")
    sections = ["layer", "rules", "exception", "dev", "test", "prod"]
    for name in ("layers.toml", "exceptions.toml", "environments.toml"):
        path = proj.root / name
        original = path.read_text(encoding="utf-8")
        for label, raw in _toml_cases(original, seed, CASES // 2, sections):
            path.write_bytes(raw)
            p = _opened(proj.root)
            if p is not None:
                _read_everything(p)
                P.prod_name(p)
            del label
        path.write_text(original, encoding="utf-8")


@pytest.mark.parametrize("text, why", [
    ('[[layer]]\ndrift = "evolve"\n', "layer 1 needs a name"),
    ('[[layer]]\nname = "bronze"\nmystery = 1\n', "a setting KratosForge doesn't know (mystery)"),
    ('[[layer]]\nname = "bronze"\nrequired_checks = 5\n', "layer bronze required_checks must be a list of names"),
    ('[[layer]]\nname = "bronze"\nretention_days = true\n', "layer bronze retention_days must be a whole number"),
    ('layer = ["bronze"]\n', "each layer must be under its own [[layer]] line"),
    ('rules = 1\n[[layer]]\nname = "bronze"\n', "[rules] must be a table of settings"),
])
def test_a_layers_file_of_the_wrong_shape_is_refused_by_name(proj, text, why):
    (proj.root / "layers.toml").write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="^The project can't be opened, because in layers.toml ") as caught:
        proj.reload()
    assert why in str(caught.value)


def test_an_exceptions_file_that_isnt_a_list_of_exceptions_is_refused_by_name(proj):
    (proj.root / "exceptions.toml").write_text('exception = ["nul"]\n', encoding="utf-8")
    with pytest.raises(ValueError, match="exceptions.toml must list each exception"):
        proj.reload()


def test_an_exception_whose_expiry_isnt_a_date_is_named_and_waives_nothing(proj):
    path = proj.entities_dir / "silver.orders.toml"
    path.write_text("\n".join(ln for ln in path.read_text(encoding="utf-8").splitlines()
                              if not ln.startswith("owner")) + "\n", encoding="utf-8")
    (proj.root / "exceptions.toml").write_text(
        '[[exception]]\nentity = "silver.orders"\nrule = "owner"\nreason = "r"\napprover = "a"\nexpires = "soon"\n',
        encoding="utf-8")
    proj.reload()
    errors = P.validate(proj, DAY)
    assert "silver.orders: exception expiry soon is not a date" in errors
    assert "silver.orders: needs an owner" in errors


# ---- data mesh files

def _mesh_files(p: P.Project) -> list[Path]:
    mesh.write_project_file(p.root, {"name": "sales", "domain": "d", "contacts": ["a@contoso.com"]})
    mesh.write_product(p.root, {"name": "orders", "status": "published", "access": "domain", "description": "d",
                                "owner": "o", "version": 2, "promise": {"within_hours": 24, "by": "06:00"},
                                "port": [{"name": "main", "entity": "silver.orders"}]})
    mesh.write_link(p.root, {"alias": "crm", "product": "crm/customers", "port": "main", "accepts": "2+",
                             "reads": {"dev": "test"}, "columns": {"id": "int64"}, "location": {"prod": "abfss://x"}})
    return [p.root / mesh.PROJECT_FILE, p.root / "metadata/products/orders.toml", p.root / "metadata/links/crm.toml"]


@pytest.mark.parametrize("seed", [1, 4])
def test_any_mesh_file_is_loaded_or_named_in_the_save_gate(proj, seed):
    files = _mesh_files(proj)
    published = [{"id": "sales/orders", "version": "1", "status": "deprecated", "deprecated_on": "2026-01-01",
                  "consumers": [{"consumer_project": "x", "reads": {"prod": "prod"}, "port": "main", "accepts": "1"}],
                  "ports": [{"port": "main", "env": "prod", "columns": {"zz": "int"}}]}]
    sections = ["project", "port", "promise", "reads", "location", "columns", "name", "alias", "status"]
    for f in files:
        original = f.read_text(encoding="utf-8")
        for label, raw in _toml_cases(original, seed, CASES // 3, sections):
            f.write_bytes(raw)
            p = _opened(proj.root)
            assert p is not None, label
            _read_everything(p)
            mesh.promises(p)
            mesh.publish_problems(p, {})
            mesh.breaking_changes(p, published, "prod", DAY)
            for link in p.links.values():
                link.summary()
        f.write_text(original, encoding="utf-8")


@pytest.mark.parametrize("rel, text, why", [
    ("metadata/links/crm.toml", 'alias = "crm"\nreads = 0\n', "reads maps each of your environments"),
    ("metadata/links/crm.toml", 'alias = "crm"\ncolumns = "id"\n', "columns maps each column to its type"),
    ("metadata/links/crm.toml", 'alias = "crm"\nlocation = { prod = "x" }\n', "[location.<environment>] table"),
    ("metadata/products/orders.toml", "name = [1]\n", "name must be text"),
])
def test_a_mesh_file_of_the_wrong_shape_is_a_load_error(proj, rel, text, why):
    path = proj.root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    _, _, _, errors = mesh.load(proj.root)
    name = f"{path.parent.name}/{path.name}"
    assert any(e.startswith(f"{name} wasn't loaded, because ") and why in e for e in errors), errors


@pytest.mark.parametrize("text", ['project = "sales"\n', "[project]\ncontacts = [1]\n", '[project]\nformat = "two"\n',
                                  "[project]\nformat = inf\n", "[project]\nname = 0\n"])
def test_a_project_file_of_the_wrong_shape_is_named_and_read_as_no_identity(proj, text):
    (proj.root / mesh.PROJECT_FILE).write_text(text, encoding="utf-8")
    info, _, _, errors = mesh.load(proj.root)
    assert info == {} and any(e.startswith(f"{mesh.PROJECT_FILE} wasn't loaded, because ") for e in errors)
    proj.reload()
    assert mesh.identity(proj)["name"] == "project"


def test_a_catalog_whose_columns_arent_tables_is_a_load_error(proj):
    path = proj.entities_dir / "silver.orders.toml"
    path.write_text(path.read_text(encoding="utf-8") + '\n[catalog]\ncolumns = [1, "a"]\n', encoding="utf-8")
    proj.reload()
    assert any("[catalog] columns must be one [catalog.columns.<column>] table" in e for e in P.validate(proj, DAY))


# ---- the Teams outbox

ROUTE = N.Route(N.DEFAULT_ROUTE, "https://example.invalid/hook")
DAMAGE: list[Any] = [None, "", "not json", "{}", '[1, null, {"a": 2}]', '"text"', "[" * 5000, 0, -1, 1.5, 10 ** 18,
                     -(10 ** 18), 1e308, float("inf"), b"\xff\xfe", "\x00", "nul"]
COLUMNS = ["created", "title", "lines", "attempts", "error", "route", "not_before"]


@pytest.mark.parametrize("seed", [1, 2])
def test_a_damaged_outbox_row_never_stops_the_others_and_is_dropped_counted(tmp_path, seed):
    rnd = random.Random(seed)
    for i in range(40):
        path = tmp_path / f"{i}" / "outbox.sqlite"
        path.parent.mkdir()
        box = N.Outbox(path, clock=lambda: 1_800_000_000.0)
        for k in range(3):
            box.add(f"t{k}", ["one", "two"], "down" if k else "")
        bad = rnd.randint(1, 3)
        with sqlite3.connect(path) as db:
            for _ in range(rnd.randint(1, 3)):
                db.execute(f"UPDATE outbox SET {rnd.choice(COLUMNS)} = ? WHERE id = ?", (rnd.choice(DAMAGE), bad))
        db.close()
        box = N.Outbox(path, clock=lambda: 1_800_000_000.0)
        posted: list[tuple[str, list[str]]] = []

        def post(url: str, title: str, lines: list[str], posted: list = posted) -> None:
            posted.append((title, lines))

        sent = N.flush(box, lambda name: ROUTE if name == N.DEFAULT_ROUTE else None, post, {}, {},
                       "Delayed since {when}.")
        assert sent >= 2 and all(isinstance(t, str) and all(isinstance(x, str) for x in lines) for t, lines in posted)
        left = box.count()
        assert box.trim() == left and box.count() == 0  # what couldn't go is dropped, and counted as dropped


def test_trimming_unreadable_outbox_rows_logs_how_many_went(tmp_path, caplog):
    path = tmp_path / "outbox.sqlite"
    box = N.Outbox(path, clock=lambda: 1_800_000_000.0)
    for k in range(3):
        box.add(f"t{k}", ["one"], "")
    with sqlite3.connect(path) as db:
        db.execute("UPDATE outbox SET lines = 'not json' WHERE id IN (1, 2)")
    db.close()
    with caplog.at_level(logging.WARNING):
        assert N.Outbox(path, clock=lambda: 1_800_000_000.0).trim() == 2
    assert "Dropped 2 kept message(s) from outbox.sqlite that this build can't read" in caplog.text


def test_an_outbox_row_with_lines_that_arent_json_doesnt_stop_the_rest(tmp_path):
    path = tmp_path / "outbox.sqlite"
    box = N.Outbox(path, clock=lambda: 1_800_000_000.0)
    box.add("first", ["a"], "")
    box.add("second", ["b"], "")
    with sqlite3.connect(path) as db:
        db.execute("UPDATE outbox SET lines = 'not json', created = 'yesterday' WHERE id = 1")
    db.close()
    posted: list[str] = []
    assert N.flush(box, lambda name: ROUTE, lambda url, title, lines: posted.append(title), {}, {}, "{when}") == 1
    assert posted == ["second"] and box.trim() == 1


# ---- X-ray's saved scan and settings

SCAN = {"scanned": "2026-11-01T00:00:00+00:00",
        "lakehouse_rows": [{"workspace_id": "ws1", "lakehouse_id": "lh1", "lakehouse_name": "LH_A", "tables": 3}],
        "findings": [{"kind": "small_files", "workspace_id": "ws1", "lakehouse_id": "lh1", "table": "t",
                      "action": "optimize", "files": 10}]}
XRAY_SETTINGS = {"xray_dismissed": {"small_files|ws1|lh1||t||": {"reason": "r", "at": "2026-01-01"}},
                 "xray_submitted": {"small_files|ws1|lh1||t||": {"job_id": "j", "submitted_at": "2026-11-02T00:00:00"}},
                 "xray_removed": {"x": "2026-01-01"}}


def _xray_service(root: Path) -> Service:
    s = Service(root=root)
    s.root.mkdir(parents=True, exist_ok=True)
    s.fabric_runs = lambda limit, refresh: [{"job_id": "j", "status": "Completed",  # type: ignore[method-assign]
                                             "finished_at": "2026-11-03T00:00:00"}]
    return s


@pytest.mark.parametrize("seed", [1])
def test_any_saved_scan_shows_or_reads_as_no_scan_and_is_never_lost(tmp_path, seed):
    for n, (label, raw) in enumerate(mutations(SCAN, seed, CASES)):
        s = _xray_service(tmp_path / f"a{n}")
        s._save_settings(**XRAY_SETTINGS)
        (s.root / "xray.json").write_bytes(raw)
        out = s.xray()
        if out["result"] is None and raw.strip():  # unreadable: set aside, not dropped
            kept = [p.read_bytes() for p in s.root.glob("xray.json*")]
            assert raw in kept, label


@pytest.mark.parametrize("seed", [1])
def test_any_xray_settings_show_the_scan(tmp_path, seed):
    for n, (label, raw) in enumerate(mutations(XRAY_SETTINGS, seed, CASES)):
        s = _xray_service(tmp_path / f"a{n}")
        (s.root / "xray.json").write_text(json.dumps(SCAN), encoding="utf-8")
        s.settings_file.parent.mkdir(parents=True, exist_ok=True)
        s.settings_file.write_bytes(raw)
        assert s.xray()["result"]["findings"], label
        s.xray_dismiss("small_files|ws1|lh1||t||", "seen")


@pytest.mark.parametrize("scan", [[1, 2], {"lakehouse_rows": ["\x00"]}, {"lakehouse_rows": [{}]},
                                  {"findings": ["é"]}, {"findings": [{"action": ["optimize"]}]}, {"findings": None}])
def test_a_saved_scan_of_another_shape_reads_as_no_scan(tmp_path, scan):
    s = _xray_service(tmp_path / "a")
    (s.root / "xray.json").write_text(json.dumps(scan), encoding="utf-8")
    assert s.xray()["result"] is None


def test_xray_settings_of_another_type_are_read_as_none(tmp_path):
    s = _xray_service(tmp_path / "a")
    (s.root / "xray.json").write_text(json.dumps(SCAN), encoding="utf-8")
    s._save_settings(xray_dismissed="all", xray_submitted={"f": ""}, xray_removed=[1])
    assert s.xray()["result"]["findings"][0]["dismissed"] is None
    assert s.xray_dismiss("f")["dismissed"]["reason"] == ""


# ---- the estate view's cached files and prices

@pytest.mark.parametrize("seed", [1])
def test_any_capacity_cache_or_test_results_file_shows_the_view(tmp_path, proj, seed):
    cached = {"observed_at": "2026-11-28T00:00:00+00:00", "partial": False,
              "environments": [{"env": "dev", "workspace_id": None, "access": "ok",
                                "observed_at": "2026-11-28T00:00:00+00:00", "capacity": {"name": "c", "sku": "F2"}}]}
    results = {"tests": [{"id": "t", "status": "failed", "message": "m"}], "passed": 0, "failed": 1, "missing": [],
               "at": "2026-11-01", "version": "abc"}
    for n, (label, raw) in enumerate(mutations(cached, seed, CASES // 2)):
        s = Service(root=tmp_path / f"c{n}")
        s.root.mkdir(parents=True)
        s._project = lambda: proj  # type: ignore[method-assign]
        s._silent_client = lambda scopes: None  # type: ignore[method-assign]  # offline: nothing reaches Fabric
        (s.root / "capacity_observations.json").write_bytes(raw)
        s._env_capacities(s.capacity_health())
        del label
    results_file = proj.local_data / "test_results.json"
    results_file.parent.mkdir(parents=True, exist_ok=True)
    s = Service(root=tmp_path / "t")
    s._project = lambda: proj  # type: ignore[method-assign]
    for label, raw in mutations(results, seed, CASES // 2):
        results_file.write_bytes(raw)
        assert isinstance(s.meta_tests()["tests"], list), label


@pytest.mark.parametrize("saved", [None, "cheap", [1], {"price_per_cu_hour": "abc"}, {"spark_cu": float("nan")},
                                   {"python_cu": -1}, {"price_per_cu_hour": {}}, {"currency": 5},
                                   {"spark_cu": float("inf")}, {"price_per_cu_hour": True}])
def test_saved_prices_that_arent_prices_keep_the_defaults(saved):
    out = costs.settings(saved)
    assert out == costs.DEFAULTS | ({k: v for k, v in saved.items() if k == "currency" and isinstance(v, str)}
                                    if isinstance(saved, dict) else {})


@pytest.mark.parametrize("value", ["abc", "nan", "inf", "1e400", float("nan"), float("inf"), "0", -2, "4GB", "\x00",
                                   [1], {}, True])
def test_a_price_that_isnt_a_number_above_0_is_refused_in_words(tmp_path, value):
    s = Service(root=tmp_path / "a")
    with pytest.raises(ValueError, match=r"^price per cu hour wasn't changed, because it must be a number more than 0"):
        s.set_cost_settings(price_per_cu_hour=value)
    assert s.set_cost_settings(price_per_cu_hour=" 0.25 ")["price_per_cu_hour"] == 0.25


def test_a_capacity_cache_of_another_shape_is_no_cache(tmp_path):
    for doc in ([1], {"environments": False}, {"environments": [{}]}, {"environments": [{"env": "dev", "capacity": 1}]}):
        path = tmp_path / "c.json"
        path.write_text(json.dumps(doc), encoding="utf-8")
        assert capacity.load(path) is None
    path.write_text("[" * 100_000, encoding="utf-8")
    assert capacity.load(path) is None


def test_a_published_record_of_another_type_doesnt_fail_a_publish_that_worked(tmp_path, proj, monkeypatch):
    s = Service(root=tmp_path / "a")
    s._save_settings(varlib_published="yesterday")
    env = proj.environments["test"]
    env["workspace_id"] = "ws"

    class Fabric:  # a fake: nothing reaches Fabric
        def save_variable_library(self, *a):
            return {"id": "vl", "created": True}

        def set_active_value_set(self, *a):
            return None

    monkeypatch.setattr(type(s), "fabric", property(lambda self: Fabric()), raising=False)
    out = s._publish_varlib(proj, "test")
    assert out["created"] and set(s._settings()["varlib_published"]) == {"test"}
    assert math.isfinite(costs.settings(s._settings().get("cost"))["price_per_cu_hour"])


# ---- key tables and source systems (meta/keys.py), read with the project

@pytest.mark.parametrize("seed", [1])
def test_any_key_table_or_source_systems_file_is_loaded_or_named(proj, seed):
    folder = proj.root / "metadata" / "keys"
    sections = ["name", "owner", "description", "source_system"]
    for f in sorted(folder.glob("*.toml")):
        original = f.read_text(encoding="utf-8")
        for label, raw in _toml_cases(original, seed, CASES // 3, sections):
            f.write_bytes(raw)
            p = _opened(proj.root)
            assert p is not None, label
            _read_everything(p)
        f.write_text(original, encoding="utf-8")


@pytest.mark.parametrize("rel, text, why", [
    ("customer.toml", 'name = ["customer"]\n', "name must be text"),
    ("customer.toml", "a = " + "9" * 5000 + "\n", "a number too long"),
    ("source_systems.toml", "source_system = true\n", "each source system must be a [[source_system]] table"),
    ("source_systems.toml", '[[source_system]]\nid = 1\ncode = "CRM"\nconnection = ""\n', "[[source_system]] table"),
])
def test_a_key_file_of_the_wrong_shape_is_named(proj, rel, text, why):
    (proj.root / "metadata" / "keys" / rel).write_text(text, encoding="utf-8")
    proj.reload()
    assert any(e.startswith(f"keys/{rel} wasn't loaded, because ") and why in e for e in P.validate(proj, DAY))


def test_a_source_system_id_too_big_for_a_whole_number_is_named(proj):
    (proj.root / "metadata" / "keys" / "source_systems.toml").write_text(
        '[[source_system]]\nid = inf\ncode = "CRM"\n', encoding="utf-8")
    proj.reload()
    assert "keys/source_systems.toml: source system CRM needs a whole-number id" in P.validate(proj, DAY)


@pytest.mark.parametrize("text", ["a = " + "9" * 5000, "a = " + "[" * 3000 + "]" * 3000])
def test_toml_past_what_tomllib_reads_is_a_load_error_or_refused_on_save(tmp_path, text):
    s = Service(root=tmp_path / "app")
    s.meta_init(str(tmp_path / "proj"), "3")
    project = s._project()
    (project.entities_dir / "silver.extra.toml").write_text(text, encoding="utf-8")
    project.reload()
    assert any(e.startswith("silver.extra.toml wasn't loaded, because it holds a number too long")
               for e in P.validate(project, DAY))
    with pytest.raises(ValueError, match="^Not saved, because the file holds a number too long"):
        s.meta_save_entity("silver.orders", text)
    (project.root / "layers.toml").write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="^The project can't be opened, because layers.toml holds a number too long"):
        project.reload()
