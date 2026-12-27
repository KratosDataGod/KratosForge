"""Fuzz the readers of savings evidence, surrogate key files and semantic view sources: realized.realize (billing
rows, a confirmed action, capacity history), realized.net_benefit and allocate (costs and CU avoided figures),
the savings exports (ledger events, realized results and validations), meta/keys.py (key table and source
system TOML files, an entity's [[keys]] blocks) and semantic_view (an Ossie document or model.bim).

Each case is a seeded mutation of a valid input: a field of the wrong type, a missing field, NaN, a huge number,
NUL, a BOM, a Windows device name, a very long name, a torn or non-UTF-8 file, or a folder where a file goes.
Every case is read or refused with ValueError (or reported in the loader's errors), never another exception, and
junk is never read as a value (text "false" as active, one id as a list of letters)."""

from __future__ import annotations

import copy
import datetime as dt
import json
import random

import pytest
import yaml

from fabric_desktop import measurement as ms
from fabric_desktop import semantic_view as sv
from fabric_desktop.meta import keys as K
from fabric_desktop.meta.project import Project
from fabric_desktop.meta.templates import init_project
from fabric_desktop.savings import exports as ex
from fabric_desktop.savings import realized as rz
from tests.settings_fuzz import ODD_VALUES
from tests.test_savings_exports import ledger
from tests.test_savings_realized import AFTER, BEFORE, BILL_F64_TO_F32, CHANGE, action, billing_action

ODD = [v for v in ODD_VALUES if not (isinstance(v, str) and len(v) > 1000)] + [
    "nul", "CON", "﻿x", "x\x00y", "a" * 300, 2 ** 70, -1e308, "2026-11-01", {"start": None}, [[[[]]]]]
A0, A1 = AFTER["start"], AFTER["end"]


def _mutate(obj, rnd):
    """One random change somewhere inside ``obj``: a value swapped for an odd one, a key dropped or a row copied."""
    if isinstance(obj, dict) and obj:
        k = rnd.choice(list(obj))
        r = rnd.random()
        if r < 0.15:
            obj.pop(k)
        elif r < 0.5 or not isinstance(obj[k], (dict, list)):
            obj[k] = copy.deepcopy(rnd.choice(ODD))
        else:
            _mutate(obj[k], rnd)
    elif isinstance(obj, list) and obj:
        i = rnd.randrange(len(obj))
        r = rnd.random()
        if r < 0.1:
            obj.append(copy.deepcopy(obj[i]))
        elif r < 0.25:
            obj[i] = copy.deepcopy(rnd.choice(ODD))
        else:
            _mutate(obj[i], rnd)


# ---- realized savings


def _money(v, cls=ms.MEASURED):
    kw = {"source": "s", "collected_at": A1} if cls == ms.MEASURED else {"method": "m", "assumptions": ["a"]}
    return ms.make(cls, "c", ms.CURRENCY, v, currency="USD", period_start=A0, period_end=A1, **kw)


def _cu(v):
    return ms.make(ms.MEASURED, "cu", ms.CU_HOURS, v, source="s", collected_at=A1, period_start=A0, period_end=A1)


@pytest.mark.parametrize("seed", [1, 2])
def test_any_billing_action_or_history_damage_is_realized_or_refused(seed):
    for i in range(400):
        rnd = random.Random(seed * 100_000 + i)
        args = [action() if rnd.random() < 0.5 else billing_action(), copy.deepcopy(BILL_F64_TO_F32),
                copy.deepcopy(BEFORE), copy.deepcopy(AFTER), [copy.deepcopy(CHANGE)]]
        for _ in range(rnd.randint(1, 3)):
            which = rnd.choice([0, 1, 1, 1, 2, 3, 4])
            if rnd.random() < 0.03:
                args[which] = copy.deepcopy(rnd.choice(ODD))
            else:
                _mutate(args[which], rnd)
        try:
            out = rz.realize(args[0], args[1], args[2], args[3], changes=args[4])
        except ValueError:
            continue
        ms.validate(out["realized_savings"])


@pytest.mark.parametrize("seed", [1, 2])
def test_any_damaged_cost_or_cu_avoided_figure_is_used_or_refused(seed):
    result = rz.realize(action(), BILL_F64_TO_F32, BEFORE, AFTER, changes=[CHANGE])
    costs_ok = [{"category": c, "cost": _money(1.0)} for c in rz.COST_CATEGORIES]
    avoided_ok = {"opt-a": _cu(10), "opt-b": _cu(30)}
    for i in range(300):
        rnd = random.Random(seed * 100_000 + i)
        costs, avoided = copy.deepcopy(costs_ok), copy.deepcopy(avoided_ok)
        for _ in range(rnd.randint(1, 3)):
            _mutate(rnd.choice([costs, avoided]), rnd)
        try:
            rz.net_benefit(result, costs)
        except ValueError:
            pass
        try:
            rz.allocate(result, avoided)
        except ValueError:
            pass


def test_billing_rows_of_the_wrong_shape_are_refused_by_name():
    for rows in (None, "rows", [None], [*BILL_F64_TO_F32[:3], 7]):
        with pytest.raises(ValueError, match="can't be read"):
            rz.realize(billing_action(), rows, BEFORE, AFTER)
    slot = copy.deepcopy(BILL_F64_TO_F32)
    slot[0]["slot"] = {"day": 1}
    with pytest.raises(ValueError, match="slot isn't text"):
        rz.realize(billing_action(), slot, BEFORE, AFTER)
    mixed = copy.deepcopy(BILL_F64_TO_F32)
    mixed[0]["cost"]["collected_at"] = 1.5  # a number among text times: each is read as a time before the latest
    assert rz.realize(billing_action(), mixed, BEFORE, AFTER)["realized"] in (True, False)
    when = copy.deepcopy(BILL_F64_TO_F32)
    when[0]["cost"]["collected_at"] = "soon"
    with pytest.raises(ValueError, match="collection time isn't a time"):
        rz.realize(billing_action(), when, BEFORE, AFTER)
    period = copy.deepcopy(BILL_F64_TO_F32)
    del period[0]["start"]
    period[0]["cost"]["period"] = "2026-11-01"
    with pytest.raises(ValueError, match="start isn't a time"):
        rz.realize(billing_action(), period, BEFORE, AFTER)
    source = copy.deepcopy(BILL_F64_TO_F32)
    source[0]["cost"]["source"] = 5
    assert rz.realize(billing_action(), source, BEFORE, AFTER)["realized"] in (True, False)


def test_an_action_or_history_of_the_wrong_shape_is_refused_not_read_as_letters():
    with pytest.raises(ValueError, match="isn't an action record"):
        rz.realize(["act-1"], BILL_F64_TO_F32, BEFORE, AFTER)
    # One id given as text was read as one optimization per letter.
    with pytest.raises(ValueError, match="optimization_ids isn't a list"):
        rz.realize(billing_action(optimization_ids="opt-a"), BILL_F64_TO_F32, BEFORE, AFTER)
    with pytest.raises(ValueError, match="optimization_ids isn't a list"):
        rz.realize(billing_action(optimization_ids=True), BILL_F64_TO_F32, BEFORE, AFTER)
    with pytest.raises(ValueError, match="capacity history can't be read"):
        rz.realize(action(), BILL_F64_TO_F32, BEFORE, AFTER, changes=[True, CHANGE])


def test_damaged_costs_and_cu_avoided_are_refused_by_name():
    result = rz.realize(action(), BILL_F64_TO_F32, BEFORE, AFTER, changes=[CHANGE])
    with pytest.raises(ValueError, match="Cost 1 can't be read"):
        rz.net_benefit(result, ["sync_overhead"])
    bad_period = [{"category": "sync_overhead", "cost": _money(1.0) | {"period": ["a", "b"]}}]
    with pytest.raises(ValueError, match="period must have a start and an end"):
        rz.net_benefit(result, bad_period)
    no_period = {k: v for k, v in _money(1.0).items() if k != "period"}
    with pytest.raises(ValueError, match="isn't inside the after period"):
        rz.net_benefit(result, [{"category": "sync_overhead", "cost": no_period}])
    with pytest.raises(ValueError, match="source must be text"):
        rz.net_benefit(result, [{"category": "sync_overhead", "cost": _money(1.0) | {"source": {"a": 1}}}])
    with pytest.raises(ValueError, match="too large"):
        rz.allocate(result, {"opt-a": _cu(1e308)})
    with pytest.raises(ValueError, match="a measurement is a record"):
        rz.allocate(result, {"opt-a": 3})
    with pytest.raises(ValueError, match="classification must be one of"):
        rz.allocate(result, {"opt-a": _cu(1) | {"classification": {"a": 1}}})


# ---- savings exports


def _reports(events, realized, validations):
    for name, report in ex.REPORTS.items():
        kw: dict = {}
        if name in ("executive_summary", "capacity", "monthly_statement", "capacity_readiness"):
            kw["realized"] = realized
        if name in ("estimated_vs_verified", "capacity_readiness"):
            kw["validations"] = validations
        yield lambda report=report, kw=kw: ex.to_csv(report(events, **kw))


@pytest.mark.parametrize("seed", [1, 2])
def test_any_damaged_ledger_realized_result_or_validation_gives_csv_or_is_refused(seed):
    events_ok = ledger()
    realized_ok = [rz.realize(action(), BILL_F64_TO_F32, BEFORE, AFTER, changes=[CHANGE]),
                   rz.realize(None, [], BEFORE, AFTER)]
    validations_ok = [{"optimization_id": "o1", "result": "verified", "at": "2026-11-10T00:00:00Z",
                       "validation_id": "v1"}]
    for i in range(120):
        rnd = random.Random(seed * 100_000 + i)
        events, realized, validations = (copy.deepcopy(events_ok), copy.deepcopy(realized_ok),
                                         copy.deepcopy(validations_ok))
        for _ in range(rnd.randint(1, 3)):
            _mutate(rnd.choice([events, events, events, realized, validations]), rnd)
        for make in _reports(events, realized, validations):
            try:
                make()
            except ValueError:
                pass


def test_ledger_events_of_the_wrong_shape_are_refused_by_name():
    events = ledger()
    with pytest.raises(ValueError, match="can't be read, because it is a NoneType"):
        ex.workspace([*events, None])
    with pytest.raises(ValueError, match="workspace_id isn't text"):
        ex.workspace([events[0] | {"workspace_id": {"id": "w1"}}, *events[1:]])
    with pytest.raises(ValueError, match="layer isn't text"):
        ex.capacity([events[0] | {"layer": ["a"]}, *events[1:]])
    with pytest.raises(ValueError, match="unknown classification"):
        ex.executive_summary([events[0] | {"classification": {"m": 1}}, *events[1:]])
    unknown = next(e for e in events if e["classification"] == ms.UNKNOWN)
    with pytest.raises(ValueError, match="has no cu_hours field"):
        ex.audit_history([{k: v for k, v in unknown.items() if k != "cu_hours"}])


def test_realized_results_and_validations_of_the_wrong_shape_are_refused_by_name():
    yes = rz.realize(action(), BILL_F64_TO_F32, BEFORE, AFTER, changes=[CHANGE])
    with pytest.raises(ValueError, match="isn't a realized.realize result"):
        ex.capacity([], realized=[yes | {"realized": "yes"}])
    with pytest.raises(ValueError, match="isn't a realized.realize result"):
        ex.capacity([], realized=[yes | {"realized_savings": {k: v for k, v in yes["realized_savings"].items()
                                                              if k != "value"}}])
    with pytest.raises(ValueError, match="capacity, period, method or reason isn't text"):
        ex.capacity_readiness([], realized=[yes | {"after": "2026-11-09"}])
    with pytest.raises(ValueError, match="capacity, period, method or reason isn't text"):
        ex.capacity_readiness([], realized=[yes | {"billing_capacity_id": {"id": 1}}])
    with pytest.raises(ValueError, match="method or reason isn't text"):
        ex.capacity_readiness([], realized=[yes | {"realized_savings": yes["realized_savings"] | {"method": True}}])
    with pytest.raises(ValueError, match="its figure isn't a number"):
        ex.capacity([], realized=[yes | {"realized_savings": yes["realized_savings"] | {"value": "12"}}])
    with pytest.raises(ValueError, match="isn't a baselines.validate result"):
        ex.estimated_vs_verified([], validations=["o1"])
    with pytest.raises(ValueError, match="needs an optimization_id"):
        ex.estimated_vs_verified([], validations=[{"optimization_id": {"a": 1}, "result": "verified"}])


# ---- surrogate key files


SYSTEMS = b'''[[source_system]]
id = 1
code = "CRM"
name = "Dynamics"
system_type = "dataverse"
active = true
[source_system.connection.dev]
server_host = "a.example"
port = 1433
'''
KEY_TABLE = b'name = "customer"\nowner = "Chris"\ndescription = "Customers"\n'
TOML_ODD = [b"1", b'"x"', b"-1", b"99999999999999999999999", b"1.7", b"nan", b"inf", b"true", b"[]", b"{}",
            b'[1, "a"]', b"{a = 1}", b'"\\u0000"', b'"' + b"x" * 5000 + b'"', b'"nul"', b'"CON"', b"2026-01-01",
            b'"\\ufeff"']


def _toml_mutation(raw: bytes, rnd: random.Random) -> bytes:
    lines = raw.split(b"\n")
    kind = rnd.choice(["value", "value", "value", "drop", "copy", "bytes", "torn", "bom", "nul", "table"])
    if kind == "value" and any(b" = " in line for line in lines):
        i = rnd.choice([i for i, line in enumerate(lines) if b" = " in line])
        lines[i] = lines[i].split(b" = ")[0] + b" = " + rnd.choice(TOML_ODD)
    elif kind == "drop" and lines:
        lines.pop(rnd.randrange(len(lines)))
    elif kind == "copy" and lines:
        i = rnd.randrange(len(lines))
        lines.insert(i, lines[i])
    elif kind == "table":
        lines = [line.replace(b"[[source_system]]", b"[source_system]") for line in lines]
        lines += [b"[source_system.connection]", b"dev = 3"]
    out = b"\n".join(lines)
    if kind == "bytes" and out:
        damaged = bytearray(out)
        for _ in range(rnd.randint(1, 3)):
            damaged[rnd.randrange(len(damaged))] = rnd.randrange(256)
        out = bytes(damaged)
    if kind == "torn" and out:
        out = out[:rnd.randrange(len(out))]
    if kind == "bom":
        out = b"\xef\xbb\xbf" + out
    if kind == "nul":
        out = out.replace(b"\n", b"\n\x00", 1)
    return out


@pytest.fixture
def proj(tmp_path):
    return init_project(tmp_path / "project", "3", "Chris", True)


def test_any_damaged_key_table_or_source_systems_file_is_read_or_reported(proj):
    keys = K.keys_dir(proj.root)
    for i in range(70):
        rnd = random.Random(i)
        systems, table = SYSTEMS, KEY_TABLE
        for _ in range(rnd.randint(1, 3)):
            if rnd.random() < 0.5:
                systems = _toml_mutation(systems, rnd)
            else:
                table = _toml_mutation(table, rnd)
        (keys / K.SOURCE_SYSTEMS_FILE).write_bytes(systems)
        (keys / "customer.toml").write_bytes(table)
        project = Project(proj.root)
        K.validate_keys(project, dt.date(2026, 11, 1))
        K.config_tables(project)
        K.write_source_systems(proj.root, project.source_systems)
        assert K.load_source_systems(proj.root)[1] == [], i  # what was read writes back and reads the same


def test_key_files_that_cant_be_read_are_reported_not_raised(proj):
    keys = K.keys_dir(proj.root)
    (keys / "nul.toml").mkdir()
    (keys / "latin.toml").write_bytes(b'name = "caf\xe9"\n')
    (keys / "flag.toml").write_bytes(b"name = true\n")
    (keys / "table.toml").write_bytes(b"name = {a = 1}\n")
    tables, errors = K.load_key_tables(proj.root)
    assert {"nul", "latin", "flag", "table"}.isdisjoint(tables)
    assert sum("can't be opened as a file" in e for e in errors) == 1
    assert sum("because it isn't UTF-8 text" in e for e in errors) == 1
    assert sum("because name must be text" in e for e in errors) == 2
    K.validate_keys(Project(proj.root), dt.date(2026, 11, 1))
    (keys / K.SOURCE_SYSTEMS_FILE).write_bytes(b'\xff[[source_system]]\nid = 1\ncode = "CRM"\n')
    assert "because it isn't UTF-8 text" in K.load_source_systems(proj.root)[1][0]


@pytest.mark.parametrize("text, readable", [
    (b'[source_system]\nid = 1\ncode = "CRM"\n', False),
    (b'source_system = ["CRM"]\n', False),
    (b'[[source_system]]\nid = 1\ncode = "CRM"\nactive = "false"\n', False),  # was read as active
    (b'[[source_system]]\nid = 1\ncode = "CRM"\nname = 2026-01-01\n', False),
    (b'[[source_system]]\nid = 1\ncode = "CRM"\nconnection = 3\n', False),
    (b'[[source_system]]\nid = 1\ncode = "CRM"\n[source_system.connection]\ndev = 3\n', False),
    (b'[[source_system]]\nid = 1\ncode = "CRM"\n[source_system.connection.dev]\nserver_host = 5\n', False),
    (b'[[source_system]]\nid = 1\ncode = "CRM"\n[source_system.connection.dev]\nport = {a = 1}\n', False),
    (b'[[source_system]]\nid = 1.7\ncode = "CRM"\n', False),  # was read as id 1
    (b'[[source_system]]\nid = inf\ncode = "CRM"\n', False),
    (b'[[source_system]]\nid = 99999999999999999999\ncode = "CRM"\n', False),
    (b'[[source_system]]\nid = true\ncode = "CRM"\n', False),
    (b'[[source_system]]\nid = "3"\ncode = "CRM"\n[source_system.connection.dev]\nport = "1433"\n', True),
])
def test_a_source_system_of_the_wrong_type_is_reported_not_read(proj, text, readable):
    (K.keys_dir(proj.root) / K.SOURCE_SYSTEMS_FILE).write_bytes(text)
    systems, errors = K.load_source_systems(proj.root)
    assert (systems != [] and errors == []) is readable, errors
    if not readable:
        assert systems == [] and errors and all(e.startswith(f"keys/{K.SOURCE_SYSTEMS_FILE}") for e in errors)
    K.config_tables(Project(proj.root))


@pytest.mark.parametrize("seed", [1, 2])
def test_any_damaged_keys_block_is_checked_without_raising(proj, seed):
    named = [n for n, e in proj.entities.items() if "keys" in e.spec]
    odd = ODD + [[{"table": 1}], [{"table": "customer", "business_key": [1, None, {"a": 1}]}], ["x"],
                 {"entity": ["a"]}]
    for i in range(60):
        rnd = random.Random(seed * 100_000 + i)
        project = Project(proj.root)
        e = project.entities[rnd.choice(named)]
        for _ in range(rnd.randint(1, 3)):
            r = rnd.random()
            if r < 0.3:
                e.spec["keys"] = copy.deepcopy(rnd.choice(odd))
            elif r < 0.5:
                e.spec["source"] = copy.deepcopy(rnd.choice(odd))
            elif r < 0.6:
                e.spec["contract"] = rnd.choice([{"columns": {"customer_sk": rnd.choice(odd)}}, rnd.choice(odd)])
            elif isinstance(e.spec.get("keys"), list) and e.spec["keys"] and isinstance(e.spec["keys"][0], dict):
                e.spec["keys"][0][rnd.choice(["table", "business_key", "zz"])] = copy.deepcopy(rnd.choice(odd))
        assert isinstance(K.validate_keys(project, dt.date(2026, 11, 1)), list)


def test_keys_blocks_of_the_wrong_type_are_reported(proj):
    project = Project(proj.root)
    e = next(e for e in project.entities.values() if "keys" in e.spec)
    e.spec["keys"] = ["customer"]
    assert f"{e.name}: key table ? is not defined in Data mesh > Design > Surrogate keys" in K.validate_keys(project)
    e.spec["keys"] = [{"table": "customer", "business_key": [{"a": 1}]}]
    assert any("business key {'a': 1} is not in the source" in x for x in K.validate_keys(project))
    e.spec["keys"] = [{"table": "customer", "business_key": "customer_id"}]
    e.spec["contract"] = {"columns": {"customer_sk": True}}
    assert any("is a surrogate key, so its type must be int" in x for x in K.validate_keys(project))
    e.spec["source"] = "bronze.customers"
    assert f"{e.name}: [[keys]] needs a source entity to read business keys from" in K.validate_keys(project)
    with pytest.raises(ValueError, match="takes one entity name"):
        K.source_entity(e)


# ---- semantic view sources


@pytest.mark.parametrize("seed", [1, 2])
def test_any_damaged_semantic_view_source_gives_safe_files_or_is_refused(seed):
    from test_model_ossie import _bim, _ossie

    ossie, bim = yaml.safe_load(_ossie()), _bim()
    for i in range(80):
        rnd = random.Random(seed * 100_000 + i)
        source = copy.deepcopy(rnd.choice([ossie, ossie, bim]))
        for _ in range(rnd.randint(1, 2)):
            _mutate(source, rnd)
        if rnd.random() < 0.25:
            source = yaml.safe_dump(source) if rnd.random() < 0.5 else json.dumps(source, default=str)
        name = "Sales" if rnd.random() < 0.85 else rnd.choice(["nul", "CON.yaml", "a" * 300, "x\x00", "AUX", "lpt1"])
        try:
            out = sv.semantic_view(source, view_name=name, split=rnd.choice(sv.SPLITS))
        except ValueError:
            continue
        for file_name in out["files"]:
            assert not set(file_name) & set("/\\\x00") and len(file_name) < 260, file_name
        sv.merged(out["files"])


def test_a_relationship_end_that_isnt_text_is_not_matched_against_query_sources():
    from test_model_ossie import _ossie

    doc = yaml.safe_load(_ossie())
    doc["relationships"][0]["to"] = {}
    out = sv.semantic_view(doc, view_name="Sales")
    assert out["files"]


@pytest.mark.parametrize("name", ["nul", "NUL.yaml", "con", "Com1", "lpt9.txt", "AUX ", " Sales", "Sales.", "..",
                                  "a/b", "a\\b", "", "   ", 5, None])
def test_a_view_name_that_cant_be_a_folder_is_refused(name):
    with pytest.raises(ValueError):
        sv.folder_name(name)


def test_a_long_or_odd_view_name_gives_a_short_safe_folder():
    assert len(sv.folder_name("a" * 5000)) <= 100
    assert sv.folder_name("x\x00y") == "x_y"
    assert sv.folder_name("Sales: 2026?") == "Sales_ 2026_"


@pytest.mark.parametrize("extra", ["timeout = 30", "encrypt = true", "note = 1.5"])
def test_a_connection_setting_keys_dont_use_is_ignored_not_a_reason_to_drop_the_system(proj, extra):
    """Only the connection fields keys read and write back are type-checked; a hand-written extra loads as before."""
    keys = K.keys_dir(proj.root)
    (keys / K.SOURCE_SYSTEMS_FILE).write_text(SYSTEMS.decode() + extra + "\n", encoding="utf-8")
    systems, errors = K.load_source_systems(proj.root)
    assert errors == [] and [s.code for s in systems] == ["CRM"]
    bad = SYSTEMS.decode().replace("port = 1433", "port = true") + extra + "\n"
    (keys / K.SOURCE_SYSTEMS_FILE).write_text(bad, encoding="utf-8")
    systems, errors = K.load_source_systems(proj.root)
    assert systems == [] and "a field has the wrong type" in errors[0]   # a field keys does use is still checked
