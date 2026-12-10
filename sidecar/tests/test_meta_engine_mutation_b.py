"""Kill tests for meta/engine.py (mutation testing batch 626, docs/quality/mutation/batch-626.md).

Started from lane A's draft and finished by lane B. Each test pins a message, a limit, a default or a branch the module's other tests left open. Most build
the engine bare (tests/test_meta_engine_mutation.py's helpers), so nothing is run."""

from __future__ import annotations

import datetime as dt
import re
from types import SimpleNamespace

import polars as pl
import pytest

from fabric_desktop.meta import engine as eng
from fabric_desktop.meta.engine import CheckStop, RunResult
from fabric_desktop.meta.store import LocalStore
from tests.module_time import own_module, own_time
from tests.test_meta_engine_mutation import Store, bare, entity, project


# ---- words and limits

def test_a_dropped_commit_names_the_table_in_the_error_or_the_runs_own():
    other = OSError("Error performing PUT https://onelake/ws/lh/Tables/silver/orders/_delta_log/0001.json")
    assert eng._commit_dropped_message(other, "bronze.events") == (
        "The connection to OneLake dropped while the commit to silver.orders was being written, so it may or may "
        "not have gone in. Look at the table's history before running this again, so an append isn't in the "
        "table twice.")
    assert "the commit to bronze.events was" in eng._commit_dropped_message(OSError("reset"), "bronze.events")


def test_up_to_5000_files_are_listed_in_the_commit_and_more_are_not():
    files = [{"path": f"f{i}", "size": 1, "modified": 1} for i in range(5001)]
    res = RunResult("r", "e", "ok")
    assert bare(_files_read=("LH", files))._files_metadata(res) == {}
    assert res.steps[0].rows == 5001 and "(over 5,000)" in res.steps[0].detail
    res = RunResult("r", "e", "ok")
    listed = bare(_files_read=("LH", files[:5000]))._files_metadata(res)
    assert list(listed) == [eng.FILES_KEY] and res.steps == []


# ---- a dimension's Unknown member

def test_the_unknown_member_has_a_date_only_when_the_entity_is_the_date_table():
    schema = pl.Schema({"sk": pl.Int64(), "code": pl.String(), "day": pl.Date()})
    plain = SimpleNamespace(name="gold.dim", keys=["code"], surrogate_key="sk", date_column=None)
    assert eng.unknown_member(schema, plain).to_dicts() == [{"sk": -1, "code": None, "day": None}]
    dated = SimpleNamespace(name="gold.dim", keys=["code"], surrogate_key="sk", date_column="day")
    assert eng.unknown_member(schema, dated).to_dicts() == [{"sk": -1, "code": None, "day": dt.date(1899, 12, 30)}]


def test_a_type_2_unknown_member_is_valid_from_1900_to_9999_and_current():
    schema = pl.Schema({"sk": pl.Int64(), "code": pl.String(), "valid_from": pl.Date(), "valid_to": pl.Date(),
                        "is_current": pl.Boolean()})
    dim = SimpleNamespace(name="gold.dim", keys=["code"], surrogate_key="sk", date_column=None)
    assert eng.unknown_member(schema, dim).row(0, named=True) | {"sk": -1} == {
        "sk": -1, "code": None, "valid_from": dt.date(1900, 1, 1), "valid_to": dt.date(9999, 12, 31), "is_current": True}


# ---- notes and the saved watermark

def test_a_sync_conflict_note_is_returned_and_kept_as_a_step():
    lost = [(1, f"0000{i}.json (conflict)") for i in range(5)]
    store = object.__new__(LocalStore)  # a synced folder is a store on this PC
    store.sync_conflicts = lambda lh, schema, table: lost if table == "orders" else []
    store.uri = lambda lh, schema, table: f"/{lh}/{schema}/{table}"
    res = RunResult("r", "silver.orders", "ok")
    note = bare(project=project(), store=store)._sync_note(entity(), res)
    assert note.startswith("another PC's write to this table was lost") and "and 2 more" in note
    assert (res.steps[-1].name, res.steps[-1].rows, res.steps[-1].seconds, res.steps[-1].detail) == ("sync", 0, 0.0, note)


def test_without_a_watermark_column_the_saved_watermark_is_the_one():
    saved = pl.DataFrame({"entity": ["silver.orders"], "run_id": ["r1"], "value": ["2026-11-01"]})
    store = SimpleNamespace(meta_where=lambda table, where: saved)
    assert bare(project=project(), store=store)._watermark(entity(spec={"load": {}})) == "2026-11-01"


# ---- types and errors

def test_a_zoned_time_is_converted_to_utc_and_a_naive_one_is_read_as_utc():
    utc = pl.Datetime("us", "UTC")
    paris = pl.DataFrame({"t": [dt.datetime(2026, 1, 1, 12)]}).with_columns(
        pl.col("t").dt.replace_time_zone("Europe/Paris"))
    assert paris.select(eng._cast(paris, "t", utc))["t"].to_list() == [dt.datetime(2026, 1, 1, 11, tzinfo=dt.timezone.utc)]
    naive = pl.DataFrame({"t": [dt.datetime(2026, 1, 1, 12)]})
    assert naive.select(eng._cast(naive, "t", utc))["t"].to_list() == [dt.datetime(2026, 1, 1, 12, tzinfo=dt.timezone.utc)]


def test_running_out_of_memory_is_found_through_an_errors_cause():
    err = RuntimeError("the read failed")
    err.__cause__ = MemoryError()
    assert eng._out_of_memory(err)


# ---- the engine's own wiring

def test_source_options_given_are_the_ones_used_and_otherwise_the_stores():
    store = SimpleNamespace(env="dev", options=lambda: {"store": "1"})
    given = lambda: {"given": "1"}  # noqa: E731
    assert eng.Engine(project(), store, dt.date(2026, 11, 11), source_options=given).source_options is given
    assert eng.Engine(project(), store, dt.date(2026, 11, 11)).source_options is store.options


def test_without_a_running_folder_no_stopped_run_is_looked_for(tmp_path):
    res = RunResult("r", "silver.orders", "ok")
    bare(running_dir=None)._record_stopped(entity(), res)
    bare(running_dir=tmp_path / "missing")._record_stopped(entity(), res)
    assert res.steps == []


def test_landing_parquet_files_too_big_for_free_memory_stop_the_run(tmp_path):
    path = tmp_path / "a.parquet"
    pl.DataFrame({"x": list(range(1000))}).write_parquet(path)
    with pytest.raises(CheckStop, match="Polars reads files whole and can't spill to disk"):
        bare(available_memory=lambda: 1)._files_fit([path])
    bare(available_memory=lambda: 10**12)._files_fit([path])


# ---- [load] deletes and the run dialog's estimate

def deleting(**kw):
    return entity(mode="incremental", deletes="soft", keys=["id"], max_deletes=("count", 10), **kw)


def test_keys_gone_from_the_source_are_those_the_new_rows_dont_bring_back():
    e = deleting()
    eng_ = bare(project=project(**{e.name: e}), store=SimpleNamespace(scan=lambda *w: pl.LazyFrame({"id": [1, 2, 3]})),
                _source_keys=lambda e: pl.DataFrame({"id": [1]}))
    res = RunResult("r", e.name, "ok")
    assert eng_._gone_keys(e, pl.DataFrame({"id": [3]}), None, res)["id"].to_list() == [2]
    # rows without the key column can't bring a key back, so every key the source lacks is gone
    assert sorted(eng_._gone_keys(e, pl.DataFrame({"x": [3]}), None, res)["id"].to_list()) == [2, 3]


def test_a_source_that_isnt_a_delta_table_has_no_estimate():
    e = entity(spec={"source": {"landing": "sales/*.csv"}})
    assert bare(project=project(**{e.name: e})).preflight(e.name) == {
        "entity": e.name, "estimate": None, "note": "only Delta sources (tables, links, entities) are estimated"}


# ---- full loads in batches

def test_a_batched_rebuilds_write_step_counts_the_rows_written_and_kept(tmp_path):
    from test_batches import DAYS, rows, run, setup

    s = setup(tmp_path, "many", True, load='mode = "incremental"\nwatermark = "modified"')
    assert run(s, batch_rows=200).status == "ok"
    s.source(rows(range(150), DAYS[0], amount=5), mode="overwrite")
    s.source(rows(range(150, 300), DAYS[1], amount=5))
    res = run(s, batch_rows=200, day=DAYS[1], backfill="full")
    write = next(st for st in res.steps if st.name == "write")
    assert res.status == "ok" and res.rows_written == 300 and write.rows == 600


# ---- the input contract

def downstream(drift: str = "ignore"):
    """silver.dst reading bronze.src, its column a renamed aa, in a layer with this drift policy."""
    from pathlib import Path

    from fabric_desktop.meta.project import Entity

    up = Entity("bronze.src", {"name": "bronze.src", "source": {"files": "raw/*.csv"},
                               "contract": {"keys": ["id"], "columns": {"id": "int64", "a": "string", "b": "string"}}},
                Path("src.toml"))
    e = Entity("silver.dst", {"name": "silver.dst", "source": {"entity": "bronze.src", "rename": {"a": "aa"}},
                              "contract": {"keys": ["id"], "columns": {"id": "int64", "aa": "string"}}}, Path("dst.toml"))
    p = project(**{up.name: up, e.name: e})
    p.layer = lambda name: SimpleNamespace(lakehouse="LH", drift=drift)
    return bare(project=p), e


def test_rows_from_another_entity_keep_only_the_columns_this_one_uses():
    engine, e = downstream()
    df = pl.DataFrame({"id": [1], "aa": ["x"], "b": ["y"]})
    res = RunResult("r", e.name, "ok")
    assert engine._contract_in(e, df, res).columns == ["id", "aa"]
    assert res.steps[-1].detail == "no drift"


def test_a_new_column_is_dropped_where_the_layer_ignores_drift():
    engine, e = downstream()
    df = pl.DataFrame({"id": [1], "aa": ["x"], "z": ["new"]})
    res = RunResult("r", e.name, "ok")
    assert engine._contract_in(e, df, res).columns == ["id", "aa"]
    assert res.steps[-1].detail == "ignored new columns z"


def test_a_commit_that_left_the_schema_as_it_was_has_no_schema_history_rows():
    schema = pl.Schema({"id": pl.Int64()})
    engine = bare(_schema_from=schema, _table_schema=lambda e, version=None: schema)
    assert engine._schema_rows(entity(), RunResult("r", "silver.orders", "ok")) == []


def test_only_a_first_batchs_empty_columns_take_the_tables_types():
    import pyarrow as pa

    first = pa.table({"x": pa.array([1, 2], pa.int64()), "y": pa.array([None, None], pa.string())})
    table = pl.Schema({"x": pl.Float64(), "y": pl.Date()})
    schema, kept = eng._first_batch_schema(SimpleNamespace(spec={}), first, table)
    assert schema.field("x").type == pa.int64() and schema.field("y").type == pa.date32()
    assert kept == {"y": pl.Date()}
    new = pa.table({"z": pa.array([None], pa.string())})
    assert eng._first_batch_schema(SimpleNamespace(spec={}), new, table) == (new.schema, {})


def test_a_new_rows_column_the_table_doesnt_have_keeps_its_type():
    df = pl.DataFrame({"id": [1], "z": [None]}, schema={"id": pl.Int64(), "z": pl.String()})
    e = SimpleNamespace(spec={}, columns={"id": "int64"})
    assert eng._fit_to_table(e, df, pl.Schema({"id": pl.Int64()})).schema == df.schema


def test_an_errors_chain_is_followed_for_20_errors_and_no_further():
    def chain(n: int) -> BaseException:
        err: BaseException = MemoryError()
        for i in range(n):
            outer = RuntimeError(f"step {i}")
            outer.__cause__ = err
            err = outer
        return err

    assert eng._out_of_memory(chain(19))
    assert not eng._out_of_memory(chain(20))


def test_a_date_column_the_table_doesnt_have_gives_the_unknown_member_no_date():
    schema = pl.Schema({"sk": pl.Int64(), "code": pl.String()})
    dim = SimpleNamespace(name="gold.dim", keys=["code"], surrogate_key="sk", date_column="day")
    assert eng.unknown_member(schema, dim).to_dicts() == [{"sk": -1, "code": None}]


def test_a_value_that_doesnt_fit_the_contract_type_becomes_empty():
    big = pl.DataFrame({"n": [1, 2**40]})
    assert big.select(eng._cast(big, "n", pl.Int32()))["n"].to_list() == [1, None]


# ---- a whole run

def test_a_run_handed_to_another_worker_raises_and_records_nothing(tmp_path):
    from contextlib import contextmanager

    from test_batches import DAYS, run, setup

    from fabric_desktop.meta import Engine, Project

    s = setup(tmp_path, "s", False)

    @contextmanager
    def taken(entity):
        raise eng.Abandoned("another worker has it")
        yield

    with pytest.raises(eng.Abandoned):
        Engine(Project(s.root), s.store, DAYS[0], table_lock=taken).run("bronze.events")
    assert s.store.meta("run_log") is None or s.store.meta("run_log").height == 0
    assert run(s).status == "ok"


def test_a_schema_history_that_cant_be_saved_is_said_once(tmp_path):
    from test_batches import run, setup

    s = setup(tmp_path, "s", False)
    append = s.store.meta_append

    def refuse(table, rows, metadata=None):
        if table == "schema_history":
            raise OSError("meta lakehouse unreachable")
        return append(table, rows, metadata=metadata)

    s.store.meta_append = refuse
    res = run(s)
    assert res.status == "ok" and res.message.count("couldn't save the schema history") == 1, res.message


def test_a_runs_seconds_are_its_own_to_the_millisecond(tmp_path, monkeypatch):
    from test_batches import run, setup

    s = setup(tmp_path, "s", False)
    ticks = iter([100.0])
    monkeypatch.setattr(own_time(monkeypatch, eng), "perf_counter", lambda: next(ticks, 101.23456))
    assert run(s).status == "ok"
    assert s.store.meta("run_log")["seconds"].to_list() == [1.235]


def test_the_watermark_comes_from_the_newest_commit_that_carries_one():
    saved = pl.DataFrame({"entity": ["silver.orders"], "run_id": ["r1"], "value": ["5"]})
    history = [{"fabric_desktop_run_id": "r2"}, {"fabric_desktop_watermark": "7", "fabric_desktop_run_id": "r3"}]
    asked = []
    store = SimpleNamespace(meta_where=lambda table, where: saved, history=lambda *a: (asked.append(a[-1]), history)[1])
    e = entity(spec={"load": {"watermark": "modified"}})
    assert bare(project=project(), store=store)._watermark(e) == "7"
    assert asked == [20]  # the last 20 commits


def test_a_stopped_runs_note_whose_run_committed_is_only_removed(tmp_path):
    import json
    import socket

    run_id = "r-20261101-090000-0123456789ab"
    note = tmp_path / f"{run_id}.json"
    note.write_text(json.dumps({"run_id": run_id, "entity": "silver.orders", "pc": socket.gethostname(),
                                "pid": 2**22 + 12345, "identity": "gone"}), encoding="utf-8")
    asked = []
    store = Store(exists=lambda *w: True,
                  history=lambda *a: (asked.append(a[-1]), [{"fabric_desktop_run_id": run_id}])[1],
                  meta_where=lambda table, where: pl.DataFrame({"run_id": []}, schema={"run_id": pl.String()}))
    res = RunResult("r-20261101-100000-ba9876543210", "silver.orders", "ok")
    bare(running_dir=tmp_path, run_id=res.run_id, project=project(), store=store)._record_stopped(entity(), res)
    assert not note.exists() and store.appended == [] and res.steps == []
    assert asked == [20]  # the last 20 commits


@pytest.mark.parametrize("load, stops", [({}, True), ({"memory_guard": True}, True), ({"memory_guard": False}, False)])
def test_a_delta_source_too_big_for_memory_stops_the_read_unless_the_guard_is_off(monkeypatch, load, stops):
    monkeypatch.setattr(eng.preflight, "too_big", lambda est, free: "too big for memory")
    e = bare(available_memory=lambda: 1)
    e._plan_read = lambda ent, full: (pl.LazyFrame({"a": [1, 2]}), ["a"], None, "read a")
    ent = entity(spec={"source": {"table": "abfss://x"}, "load": load})
    res = RunResult("r", ent.name, "ok")
    if stops:
        with pytest.raises(CheckStop, match="^too big for memory$"):
            e._read(ent, res, False)
    else:
        assert e._read(ent, res, False).height == 2 and res.rows_read == 2


def test_an_upstream_entity_not_loaded_yet_stops_the_read():
    up = entity("silver.up")
    e = bare(project=project(**{"silver.up": up}), store=Store(table=lambda *a: (None, "u", None)))
    with pytest.raises(CheckStop, match=r"^silver\.up has not been loaded in dev yet$"):
        e._open_source(entity(spec={"source": {"entity": "silver.up"}}))


@pytest.mark.parametrize("limit, said", [(("share", 0.25), "(25%)"), (("count", 1), "(1 key)")])
def test_too_many_deletes_name_the_limit_as_a_share_or_a_count(limit, said):
    e = entity(mode="incremental", deletes="hard", keys=["id"], max_deletes=limit)
    eng_ = bare(project=project(**{e.name: e}), store=SimpleNamespace(scan=lambda *w: pl.LazyFrame({"id": [1, 2, 3, 4]})),
                _source_keys=lambda e: pl.DataFrame({"id": [1, 2]}))
    words = f"2 keys of 4 live keys in silver.orders are gone from the source, more than max_deletes allows {said}."
    with pytest.raises(CheckStop, match=re.escape(words)):
        eng_._gone_keys(e, pl.DataFrame({"x": [1]}), None, RunResult("r", e.name, "ok"))


def test_a_batched_rebuild_plans_a_full_read_and_leaves_an_empty_source_to_the_ordinary_path():
    asked = []
    e = bare(_before_read=lambda ent, backfill: None)
    e._plan_read = lambda ent, full: (asked.append(full), (pl.LazyFrame({"d": []}, schema={"d": pl.Int64}), ["d"], None, ""))[1]
    ent = entity(mode="incremental", spec={"source": {"table": "abfss://x"}, "load": {"batch_by": "d"}})
    assert e._run_batched(ent, RunResult("r", ent.name, "ok"), "full") is False
    assert asked == [True]


def test_a_batched_load_reads_the_next_batch_only_when_the_writer_asks_for_it(tmp_path, monkeypatch):
    import itertools
    import threading

    import pyarrow as pa
    from test_batches import run, setup

    s = setup(tmp_path, "many", True)
    checked, second = [], threading.Event()
    real_checks = eng.Engine._checks

    def checks(self, *a, **kw):
        checked.append(1)
        if len(checked) == 2:
            second.set()
        return real_checks(self, *a, **kw)

    monkeypatch.setattr(eng.Engine, "_checks", checks)
    real_write, early = s.store.write_stream, []

    def write_stream(lh, schema, table, reader, **kw):
        first = reader.read_next_batch()  # the first batch is the writer's; the second isn't asked for yet
        early.append(second.wait(1.0))
        return real_write(lh, schema, table, pa.RecordBatchReader.from_batches(
            reader.schema, itertools.chain([first], reader)), **kw)

    s.store.write_stream = write_stream
    res = run(s, batch_rows=200)
    assert res.status == "ok", res.message
    assert early == [False] and len(checked) == 3


def test_a_failed_batched_write_reads_no_further_batch(tmp_path, monkeypatch):
    from test_batches import run, setup

    s = setup(tmp_path, "many", True)
    checked = []
    real_checks = eng.Engine._checks
    monkeypatch.setattr(eng.Engine, "_checks", lambda self, *a, **kw: (checked.append(1), real_checks(self, *a, **kw))[1])

    def write_stream(lh, schema, table, reader, **kw):
        reader.read_next_batch()
        raise RuntimeError("the writer broke")

    s.store.write_stream = write_stream
    res = run(s, batch_rows=200)
    assert res.status == "failed" and "the writer broke" in res.message, res.message
    assert len(checked) == 1


def test_a_batched_loads_quality_results_are_summed_per_check_and_action():
    e = bare(run_id="r", _dq=[{"check": "c", "action": "warn", "failed": 2}, {"check": "c", "action": "warn", "failed": 3},
                              {"check": "c", "action": "quarantine", "failed": 1}])
    e._fold(RunResult("r", "bronze.events", "ok"), 0)
    assert e._dq == [{"run_id": "r", "entity": "bronze.events", "check": "c", "failed": 5, "action": "warn"},
                     {"run_id": "r", "entity": "bronze.events", "check": "c", "failed": 1, "action": "quarantine"}]


def test_files_are_recovered_only_from_a_commit_with_a_run_not_saved():
    import json

    def listed(*names):
        return json.dumps({"lakehouse": "LH_Bronze", "files": [[n, 1, "m"] for n in names]})

    saved = pl.DataFrame({"path": ["a.csv"], "size": [1], "modified": ["m"], "run_id": ["r1"]})
    history = [{eng.FILES_KEY: listed("nobody.csv")}, {"fabric_desktop_run_id": "r1", eng.FILES_KEY: listed("d.csv")},
               {"fabric_desktop_run_id": "r3"}, {"fabric_desktop_run_id": "r2", eng.FILES_KEY: listed("b.csv")}]
    asked = []
    e = bare(project=project(), _files_recovered=[],
             store=SimpleNamespace(meta_where=lambda *a: saved, history=lambda *a: (asked.append(a[-1]), history)[1]))
    done = e._loaded_files(entity(), "LH_Bronze", RunResult("r", "silver.orders", "ok"))
    assert asked == [20]  # the last 20 commits
    assert done == {("a.csv", 1, "m"), ("b.csv", 1, "m")}
    assert [f["path"] for f in e._files_recovered] == ["b.csv"]


def test_a_type_2_lookup_takes_the_version_valid_on_the_rows_date():
    from pathlib import Path

    from fabric_desktop.meta.project import Entity

    dim = Entity("gold.dim_customer", {"scd": {"surrogate_key": "sk"}}, Path("dim.toml"))
    rows = pl.DataFrame({"code": ["A", "A"], "sk": [1, 2], "valid_from": [dt.date(2020, 1, 1), dt.date(2025, 1, 1)],
                         "valid_to": [dt.date(2025, 1, 1), dt.date(9999, 12, 31)]})
    e = bare(project=project(**{dim.name: dim}), store=Store(scan=lambda *a: rows.lazy()))
    facts = pl.DataFrame({"code": ["A", "A"], "day": [dt.date(2021, 6, 1), dt.date(2026, 6, 1)]})
    out = e._lookup(facts, {"dim": dim.name, "as": "customer_sk", "on": "code", "at": "day"}, RunResult("r", "x", "ok"))
    assert out["customer_sk"].to_list() == [1, 2]


@pytest.mark.parametrize("spec", [{}, {"source": {"table": "abfss://x"}, "step": {"custom": "steps:run"}}])
def test_without_a_source_or_with_a_custom_step_columns_the_rows_lack_arent_drift(spec):
    from pathlib import Path

    from fabric_desktop.meta.project import Entity

    e = Entity("silver.dst", {"name": "silver.dst", **spec,
                              "contract": {"keys": ["id"], "columns": {"id": "int64", "a": "string"}}}, Path("dst.toml"))
    p = project(**{e.name: e})
    p.layer = lambda name: SimpleNamespace(lakehouse="LH", drift="strict")
    res = RunResult("r", e.name, "ok")
    assert bare(project=p)._contract_in(e, pl.DataFrame({"id": [1]}), res).columns == ["id"]
    assert res.steps[-1].detail == "no drift"


def test_the_checks_step_counts_the_rows_that_pass():
    e = bare(run_id="r", _dq=[], _seen=None, _quarantine=lambda *a: None)
    ent = entity(spec={"check": [{"column": "v", "not_null": True, "on_fail": "quarantine"}]})
    res = RunResult("r", ent.name, "ok")
    kept, n_bad = e._checks(ent, pl.DataFrame({"v": [1, None, 3, None, None]}), res)
    assert kept.height == 2 and n_bad == 3 and res.quarantined == 3
    assert (res.steps[-1].rows, res.steps[-1].detail) == (2, "1 check, 3 rows quarantined")


def test_a_merge_without_soft_deletes_counts_every_row_even_where_the_table_has_is_deleted():
    table = pl.LazyFrame(schema={"id": pl.Int64, "v": pl.String, "is_deleted": pl.Boolean})
    ent = entity(keys=["id"], soft_deletes=False)
    e = bare(project=project(), store=Store(scan=lambda *a: table, upsert=lambda *a, **kw: (5, {})))
    version, said = e._write_merged(ent, pl.DataFrame({"id": [1, 2], "v": ["a", "b"]}), "upsert", None, {})
    assert version == 5 and said == "merged 2 rows on id: 0 updated, 0 new (Delta MERGE rewrote 0 files, added 0)"


def test_a_merged_dimension_write_saves_its_watermark(tmp_path):
    from test_large_tables import DAY1, DAY2, Dims

    d = Dims(tmp_path, True)
    toml = d.root / "metadata" / "entities" / "bronze.dim1.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace('mode = "scd1"', 'mode = "scd1"\nwatermark = "customer_id"'),
                    encoding="utf-8")
    d.load([(i, "Oslo", f"c{i}") for i in range(1, 201)], DAY1)
    res = d.load([(300, "Rome", "c300")], DAY2)[0]
    assert "Delta MERGE" in next(s.detail for s in res.steps if s.name == "write")
    marks = d.store.meta_where("watermarks", pl.col("entity") == "bronze.dim1")
    assert marks["value"].to_list() == ["200", "300"]


def test_a_soft_delete_merge_with_no_key_gone_marks_nothing(tmp_path):
    from test_batches import DAYS, run, setup
    from test_large_tables import rows

    s = setup(tmp_path, "s", False, load='mode = "incremental"\ndeletes = "soft"')
    assert run(s).status == "ok"
    s.source(rows(range(0, 600), DAYS[0]), mode="overwrite")  # every key is still there
    res = run(s, day=dt.date(2026, 10, 2))
    assert res.status == "ok", res.message
    write = next(st.detail for st in res.steps if st.name == "write")
    assert "merged 600 rows on id" in write and "deleted" not in write


@pytest.mark.parametrize("overwrite, typed", [(None, pl.Int64()), (False, pl.Int64()), (True, pl.String())])
def test_an_empty_column_takes_the_tables_type_unless_the_schema_is_overwritten(overwrite, typed):
    df = pl.DataFrame({"id": [1], "z": [None]}, schema={"id": pl.Int64(), "z": pl.String()})
    contract = {} if overwrite is None else {"overwrite_schema": overwrite}
    e = SimpleNamespace(spec={"contract": contract}, columns={"id": "int64", "z": "int64"})
    assert eng._fit_to_table(e, df, pl.Schema({"id": pl.Int64(), "z": pl.Int64()})).schema["z"] == typed


def test_rows_by_key_put_empty_keys_last():
    out = eng._by_key(pl.DataFrame({"k": [None, 2, 1], "n": [0, 1, 2]}), ["k"])
    assert out["k"].to_list() == [1, 2, None]


def test_a_runs_message_carries_the_sync_note_once(tmp_path):
    from test_batches import run, setup

    s = setup(tmp_path, "s", False)
    s.store.sync_conflicts = lambda lh, schema, table: [(1, "00001.json (conflict)")] if table == "events" else []
    res = run(s)
    assert res.status == "ok" and res.message.startswith("another PC's write to this table was lost")
    assert res.message.count("another PC's write") == 1


def test_a_stopped_runs_note_whose_process_still_runs_is_left_alone(tmp_path, monkeypatch):
    import json
    import socket

    from fabric_desktop import schedule_service

    monkeypatch.setattr(schedule_service, "_pid_alive", lambda pid, identity=None: True)
    run_id = "r-20261101-090000-0123456789ab"
    note = tmp_path / f"{run_id}.json"
    note.write_text(json.dumps({"run_id": run_id, "entity": "silver.orders", "pc": socket.gethostname(),
                                "pid": 2**22 + 12345}), encoding="utf-8")
    store = Store(exists=lambda *w: True, history=lambda *a: [{"fabric_desktop_run_id": run_id}],
                  meta_where=lambda table, where: pl.DataFrame({"run_id": []}, schema={"run_id": pl.String()}))
    res = RunResult("r-20261101-100000-ba9876543210", "silver.orders", "ok")
    bare(running_dir=tmp_path, run_id=res.run_id, project=project(), store=store)._record_stopped(entity(), res)
    assert note.exists() and store.appended == [] and res.steps == []


def test_a_stopped_runs_record_keeps_its_contexts_numbers_and_cuts_its_text(tmp_path, monkeypatch):
    import json
    import socket

    from fabric_desktop import schedule_service

    monkeypatch.setattr(schedule_service, "_pid_alive", lambda pid, identity=None: False)
    run_id = "r-20261101-090000-0123456789ab"
    (tmp_path / f"{run_id}.json").write_text(json.dumps({
        "run_id": run_id, "entity": "silver.orders", "pc": socket.gethostname(), "pid": 2**22 + 12345,
        "attempt": 2, "trigger": "x" * 300, "other": "not context"}), encoding="utf-8")
    # the run log has another run of this entity, and this run id under another entity: neither is this run
    other = pl.DataFrame({"entity": ["silver.orders", "silver.other"], "run_id": ["r-20261031-090000-0123456789ab", run_id]})
    store = Store(exists=lambda *w: False, meta_where=lambda table, where: other.filter(where))
    res = RunResult("r-20261101-100000-ba9876543210", "silver.orders", "ok")
    bare(running_dir=tmp_path, run_id=res.run_id, project=project(), store=store,
         run_context={"attempt": 1, "trigger": "y"})._record_stopped(entity(), res)
    [(table, [row])] = store.appended
    assert table == "run_log" and row["attempt"] == 2 and row["trigger"] == "x" * 200 and "other" not in row


def unlogged(rows):
    run = "r-20261111-120000-0123456789ab"
    asked = []
    store = Store(history=lambda *a: (asked.append(a[-1]), [{"fabric_desktop_run_id": run, "timestamp": 0, "version": 4}])[1],
                  meta_where=lambda *a: pl.DataFrame({"run_id": []}, schema={"run_id": pl.String}),
                  read_where=lambda *a: (rows, None))
    e = bare(project=project(), store=store, run_id="r-20261112-090000-aaaaaaaaaaaa")
    e._record_unlogged(entity(), RunResult(e.run_id, "silver.orders", "ok"))
    return asked, store.appended


def test_an_unlogged_run_is_looked_for_in_the_last_20_commits():
    asked, _ = unlogged(None)
    assert asked == [20]


@pytest.mark.parametrize("rows, load_date, written", [
    (None, "", None),
    (pl.DataFrame({"_run_id": [], "_loaded_at": []}, schema={"_run_id": pl.String, "_loaded_at": pl.Date}), "", 0),
    (pl.DataFrame({"_run_id": ["r"], "_loaded_at": [dt.datetime(2026, 11, 11, 9, 30)]}), "2026-11-11T09:30:00", 1)])
def test_an_unlogged_runs_load_date_comes_from_its_rows_when_it_has_any(rows, load_date, written):
    _, appended = unlogged(rows)
    [(_, [row])] = appended
    assert (row["load_date"], row["rows_written"]) == (load_date, written)


def test_a_files_source_whose_lakehouse_cant_be_listed_raises_as_it_was():
    def missing(where, pattern):
        raise LookupError("no LH_Silver")

    e = bare(project=project(), store=Store(list_files=missing))
    with pytest.raises(LookupError, match="^no LH_Silver$"):
        e._read(entity(spec={"source": {"files": "raw/*.csv"}}), RunResult("r", "silver.orders", "ok"), False)


def test_a_files_source_with_no_file_matching_stops():
    e = bare(project=project(), store=Store(list_files=lambda where, pattern: []))
    with pytest.raises(CheckStop, match=r"^no files match raw/\*\.csv in LH_Silver/Files$"):
        e._read(entity(spec={"source": {"files": "raw/*.csv"}}), RunResult("r", "silver.orders", "ok"), False)


def test_the_source_keys_go_through_the_key_columns_clean_rules_but_never_a_dedupe(monkeypatch):
    monkeypatch.setattr(eng, "lazy", lambda *a: pl.LazyFrame({"id": [" a", "b ", "c"], "modified": [1, 2, 3]}))
    rules = [{"column": "id", "trim": True}, {"column": "id", "dedupe_keep": "newest:modified"},
             {"column": "modified", "null_if": [1]}]
    ent = entity(keys=["id"], columns={"id": "string"}, spec={"source": {"table": "t"}, "clean": rules})
    e = bare(_src_keys=None, _open_source=lambda ent: ("t", "uri", None))
    assert sorted(e._source_keys(ent)["id"].to_list()) == ["a", "b", "c"]


@pytest.mark.parametrize("load, guarded", [({}, True), ({"memory_guard": False}, False)])
def test_a_files_source_is_read_with_the_memory_check_unless_the_guard_is_off(load, guarded):
    given = []

    def read_files(where, pattern, todo, before_read=None):
        given.append(before_read)
        return pl.DataFrame({"a": [1]}), ["f1"]

    e = bare(project=project(), store=Store(list_files=lambda where, pattern: [{"path": "f1", "size": 1, "modified": "m"}],
                                            read_files=read_files))
    ent = entity(mode="full", spec={"source": {"files": "raw/*.csv", "add_source_columns": False}, "load": load})
    assert e._read(ent, RunResult("r", ent.name, "ok"), True).height == 1
    assert given == [e._files_fit if guarded else None]


@pytest.mark.parametrize("scores, status", [([None, None, None], "ok"), ([None, "x", "x"], "failed"),
                                            ([None, "7", "7"], "failed")])
def test_a_batch_after_one_that_left_a_column_empty_is_checked_only_where_it_has_values(tmp_path, scores, status):
    from deltalake import write_deltalake
    from test_batches import _batched, _scored, _scored_table

    s = _scored_table(tmp_path)
    write_deltalake(str(s.src), _scored(scores).to_arrow(), mode="overwrite", schema_mode="overwrite")
    res = _batched(s).run("bronze.events")
    assert res.status == status, res.message
    assert (res.message == "") is (status == "ok")
    assert res.message.startswith("schema change refused: score int64 to string would narrow") is (status == "failed")


@pytest.mark.parametrize("sks", [[], [-1]])
def test_a_dimension_merge_into_a_table_with_no_real_key_yet_numbers_new_keys_from_1(sks):
    from tests.test_meta_engine_cov3 import PROJECT, ent

    dim = ent("gold.dim_customer", contract={"keys": ["code"], "columns": {"code": "float64", "city": "string"}},
              load={"mode": "scd1"}, scd={"surrogate_key": "sk"})
    table = pl.DataFrame({"sk": sks, "code": [None] * len(sks), "city": ["Unknown"] * len(sks)},
                         schema={"sk": pl.Int64, "code": pl.Float64, "city": pl.String})
    upserts = []
    store = SimpleNamespace(version=lambda *a: 3, scan=lambda *a: table.lazy(), count=lambda *a: 100,
                            upsert=lambda *a, **k: (upserts.append(k), (4, {}))[1])
    e = bare(project=PROJECT, load_date=dt.date(2026, 11, 19), store=store)
    version, detail, rows = e._write_dimension(dim, pl.DataFrame({"code": [1.0], "city": ["Oslo"]}), {})
    assert upserts[0]["new_from"] == ("sk", 1)
    assert detail.endswith("(Delta MERGE rewrote 0 files, added 0)")


def test_a_duration_lookback_on_a_number_watermark_is_named_as_written():
    e = entity(spec={"load": {"watermark": "n", "lookback": "2 hours"}})
    with pytest.raises(CheckStop, match=r"^load lookback '2 hours' doesn't fit the watermark's type \(Int64\): "
                                        r"use a whole number$"):
        eng._wm_minus(e, 5, pl.Int64())


def test_every_row_but_the_unknown_member_is_a_real_one_even_key_0():
    df = pl.DataFrame({"sk": [-1, 0, 1], "id": [None, 10, 10], "is_current": [True, True, True],
                       "valid_from": [eng.FAR_PAST] * 3, "valid_to": [eng.FAR_FUTURE] * 3})
    assert eng.scd2_invariants(df, "sk", ["id"])[0] == "1 keys without exactly one current row"


def test_a_batch_id_is_the_prefix_and_8_hex_digits(monkeypatch):
    monkeypatch.setattr(eng, "run_order", lambda project: ["a", "b"])
    given = []
    e = bare(project=SimpleNamespace(entities={n: SimpleNamespace(reads=list) for n in "ab"}), batch_prefix="b-")
    e.run = lambda n, backfill=None, batch_id=None: (given.append(batch_id), RunResult("r", n, "ok"))[1]
    e.run_many()
    assert len(set(given)) == 1 and len(given) == 2
    assert given[0].startswith("b-") and len(given[0]) == 10 and int(given[0][2:], 16) >= 0


def test_custom_code_reads_a_loaded_table_without_system_columns_and_not_one_never_loaded():
    loaded = {"silver.a": pl.DataFrame({"x": [1], "_run_id": ["r"], "_loaded_at": [dt.date(2026, 11, 1)]})}
    e = bare(run_id="r", load_date=dt.date(2026, 11, 2), store=Store(), read_entity=loaded.get)
    ent = entity(spec={}, code_reads=lambda: ["silver.a", "silver.b"])
    ctx = eng.HookContext(e, ent)
    assert ctx.read_table("silver.a").columns == ["x"]
    with pytest.raises(LookupError, match=r"^silver\.b has not been loaded in dev yet$"):
        ctx.read_table("silver.b")


@pytest.mark.parametrize("backfill, logged", [(None, ""), ("full", "full")])
def test_a_runs_log_row_names_its_backfill(tmp_path, backfill, logged):
    from test_batches import run, setup

    s = setup(tmp_path, "s", False)
    assert run(s, backfill=backfill).status == "ok"
    assert s.store.meta_where("run_log", pl.col("entity") == "bronze.events")["backfill"].to_list() == [logged]


def test_a_steps_seconds_are_the_time_since_it_started_to_the_millisecond(monkeypatch):
    monkeypatch.setattr(own_time(monkeypatch, eng), "perf_counter", lambda: 10.12345)
    res = RunResult("r", "silver.orders", "ok")
    bare()._step(res, "read", 10.0, 3, "d")
    assert (res.steps[0].name, res.steps[0].rows, res.steps[0].seconds, res.steps[0].detail) == ("read", 3, 0.123, "d")


@pytest.mark.parametrize("columns, added", [({"a": "int64", "_load_date": "date"}, True), ({"a": "int64"}, False)])
def test_rows_from_files_get_the_load_date_where_the_contract_has_it(columns, added):
    e = bare(project=project(), load_date=dt.date(2026, 11, 2),
             store=Store(list_files=lambda where, pattern: [{"path": "f1", "size": 1, "modified": "m"}],
                         read_files=lambda *a, **kw: (pl.DataFrame({"a": [1]}), ["f1"])))
    ent = entity(mode="full", columns=columns, spec={"source": {"files": "raw/*.csv"}, "load": {"memory_guard": False}})
    df = e._read(ent, RunResult("r", ent.name, "ok"), True)
    assert df.to_dicts() == [{"a": 1, "_load_date": dt.date(2026, 11, 2)} if added else {"a": 1}]


def test_a_batched_load_saves_the_newest_watermark_of_all_its_batches(tmp_path):
    from test_batches import DAYS, run, setup

    s = setup(tmp_path, "many", True, load='mode = "incremental"\nwatermark = "modified"')
    res = run(s, batch_rows=200)
    assert res.status == "ok" and any(st.name == "plan batches" for st in res.steps), res.message
    marks = s.store.meta_where("watermarks", pl.col("entity") == "bronze.events")["value"].to_list()
    assert marks == [DAYS[-1].isoformat()]


def test_a_batched_rebuild_without_a_set_batch_size_plans_the_rows_it_keeps_by_memory(tmp_path, monkeypatch):
    from test_batches import DAYS, rows, run, setup

    monkeypatch.setattr(eng.batches_mod, "batch_rows", lambda est, free: 200)
    s = setup(tmp_path, "many", True, load='mode = "incremental"\nwatermark = "modified"')
    assert run(s).status == "ok"
    s.source(rows(range(150), DAYS[0], amount=5), mode="overwrite")
    s.source(rows(range(150, 300), DAYS[1], amount=5))
    res = run(s, day=DAYS[1], backfill="full")
    assert res.status == "ok", res.message
    assert res.rows_written == 300 and next(st for st in res.steps if st.name == "write").rows == 600


def test_a_replay_rewrite_says_it_replayed_the_rows(tmp_path):
    from test_large_tables import DAY1, Setup, rows

    s = Setup(tmp_path, False)
    s.source(rows(range(10), DAY1))
    s.run()
    fixed = rows([3], DAY1, amount=7).select(pl.all().cast(pl.String))
    res, held = s.engine().replay("bronze.events", fixed)
    assert res.status == "ok" and held is None, res.message
    assert s.write_step(res).startswith("replayed 1 row; ")
    assert s.table().filter(pl.col("id") == 3)["amount"].to_list() == [7.0]


def test_an_oldest_dedupe_keeps_the_dated_row_over_one_without_an_order_value():
    # "newest" with an empty order value is a known open bug (batch 626), so only "oldest" is checked here.
    df = pl.DataFrame({"id": [1, 1], "m": [1, None], "v": ["dated", "undated"]})
    oldest, _ = eng.apply_clean(df, [{"dedupe_keep": "oldest:m"}], ["id"])
    assert oldest["v"].to_list() == ["dated"]


def test_a_dedupe_keeps_the_rows_in_the_order_of_its_column():
    df = pl.DataFrame({"id": list(range(1000)) * 2, "m": range(2000)})
    out, changed = eng.apply_clean(df, [{"dedupe_keep": "newest:m"}], ["id"])
    assert changed == 1000 and out["m"].to_list() == list(range(1000, 2000))


def test_rows_loaded_before_soft_deletes_were_turned_on_are_live(tmp_path):
    from deltalake import DeltaTable
    from test_batches import DAYS, run, setup
    from test_large_tables import rows

    s = setup(tmp_path, "s", False, load='mode = "incremental"\nwatermark = "modified"')
    assert run(s).status == "ok"
    toml = s.root / "metadata" / "entities" / "bronze.events.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace('mode = "incremental"', 'mode = "incremental"\ndeletes = "soft"'),
                    encoding="utf-8")
    s.source(rows(range(600, 610), DAYS[-1] + dt.timedelta(days=1)))
    res = run(s, day=DAYS[-1] + dt.timedelta(days=1), backfill="none")
    assert res.status == "ok", res.message
    table = pl.from_arrow(DeltaTable(s.store.uri("LH_Bronze", "dbo", "events")).to_pyarrow_table())
    assert table.height == 610 and table["is_deleted"].to_list() == [False] * 610


def test_a_run_whose_note_is_already_gone_says_nothing_about_it(tmp_path, caplog):
    e = bare(run_id="r", _running=tmp_path / "r.json")
    with caplog.at_level("WARNING"):
        e._unmark_running()
    assert e._running is None and caplog.records == []


def test_a_disk_full_before_the_commit_says_the_table_was_not_changed(tmp_path):
    import errno

    from test_batches import run, setup

    s = setup(tmp_path, "s", False)

    def full(*a, **kw):
        raise OSError(errno.ENOSPC, "No space left on device")

    s.store.write = full
    res = run(s)
    assert res.status == "failed" and res.message.startswith("The disk is full")
    assert "The table was not changed. Free some space and run it again." in res.message
    [error] = [st for st in res.steps if st.name == "error"]
    assert (error.rows, error.seconds) == (0, 0.0) and "No space left on device" in error.detail


def test_a_committed_runs_note_removed_meanwhile_is_no_trouble(tmp_path):
    import json
    import socket

    run_id = "r-20261101-090000-0123456789ab"
    note = tmp_path / f"{run_id}.json"
    note.write_text(json.dumps({"run_id": run_id, "entity": "silver.orders", "pc": socket.gethostname(),
                                "pid": 2**22 + 12345, "identity": "gone"}), encoding="utf-8")

    def history(*a):
        note.unlink()  # another run took care of it
        return [{"fabric_desktop_run_id": run_id}]

    store = Store(exists=lambda *w: True, history=history,
                  meta_where=lambda table, where: pl.DataFrame({"run_id": []}, schema={"run_id": pl.String()}))
    res = RunResult("r-20261101-100000-ba9876543210", "silver.orders", "ok")
    bare(running_dir=tmp_path, run_id=res.run_id, project=project(), store=store)._record_stopped(entity(), res)
    assert store.appended == [] and res.steps == []


def test_an_appends_token_is_the_run_id_and_8_hex_digits():
    given = []
    e = bare(run_id="r-1", store=Store())
    assert e._after_commit(RunResult("r-1", "silver.orders", "ok"), "x", ("LH", "meta", "t"), given.append)
    [token] = [m[eng.APPEND_KEY] for m in given]
    assert token.startswith("r-1:") and len(token) == len("r-1:") + 8 and int(token[4:], 16) >= 0


def test_a_stopped_runs_note_removed_while_it_was_recorded_is_no_trouble(tmp_path, monkeypatch):
    import json
    import socket

    from fabric_desktop import schedule_service

    monkeypatch.setattr(schedule_service, "_pid_alive", lambda pid, identity=None: False)
    run_id = "r-20261101-090000-0123456789ab"
    note = tmp_path / f"{run_id}.json"
    note.write_text(json.dumps({"run_id": run_id, "entity": "silver.orders", "pc": socket.gethostname(),
                                "pid": 2**22 + 12345}), encoding="utf-8")

    class Removing(Store):
        def meta_append(self, table, rows, metadata=None):
            super().meta_append(table, rows, metadata)
            note.unlink()

    store = Removing(exists=lambda *w: False,
                     meta_where=lambda table, where: pl.DataFrame({"run_id": []}, schema={"run_id": pl.String()}))
    res = RunResult("r-20261101-100000-ba9876543210", "silver.orders", "ok")
    bare(running_dir=tmp_path, run_id=res.run_id, project=project(), store=store, run_context={})._record_stopped(
        entity(), res)
    assert len(store.appended) == 1 and [s.name for s in res.steps] == ["record"]


def test_an_append_that_cant_be_saved_is_a_record_step_and_on_the_message(monkeypatch):
    monkeypatch.setattr(own_time(monkeypatch, eng), "sleep", lambda s: None)

    def broken(m):
        raise RuntimeError("no room")

    res = RunResult("r-1", "silver.orders", "ok")
    assert not bare(run_id="r-1", store=Store())._after_commit(res, "the watermark", ("LH", "meta", "t"), broken)
    note = "couldn't save the watermark (RuntimeError: no room)"
    assert [(s.name, s.rows, s.seconds, s.detail) for s in res.steps] == [("record", 0, 0.0, note)]
    assert res.message == note


def test_without_the_tables_history_the_saved_list_of_loaded_files_is_all_there_is():
    def no_history(*a):
        raise OSError("gone")

    saved = pl.DataFrame({"path": ["a.csv"], "size": [1], "modified": ["m"], "run_id": ["r1"]})
    e = bare(project=project(), _files_recovered=[], store=SimpleNamespace(meta_where=lambda *a: saved, history=no_history))
    res = RunResult("r", "silver.orders", "ok")
    assert e._loaded_files(entity(), "LH_Bronze", res) == {("a.csv", 1, "m")}
    assert [(s.name, s.rows, s.seconds, s.detail) for s in res.steps] == [
        ("files", 0, 0.0, ("couldn't read the table's history (OSError: gone), so only the saved list of loaded "
                           "files is used"))]


def test_an_incremental_rewrite_says_it_merged_on_the_keys(tmp_path):
    from test_large_tables import DAY1, DAY2, Setup, rows

    s = Setup(tmp_path, False)
    s.source(rows(range(10), DAY1))
    s.run()
    s.source(rows([3, 20], DAY2, amount=9))
    assert s.write_step(s.run(day=DAY2)).startswith("merged 2 rows on id; ")


def test_four_set_aside_files_are_named_as_three_and_one_more():
    lost = [(1, f"0000{i}.json (conflict)") for i in range(4)]
    store = object.__new__(LocalStore)
    store.sync_conflicts = lambda lh, schema, table: lost if table == "orders" else []
    store.uri = lambda lh, schema, table: f"/{lh}/{schema}/{table}"
    note = bare(project=project(), store=store)._sync_note(entity(), RunResult("r", "silver.orders", "ok"))
    assert "00002.json (conflict) and 1 more in" in note


def test_a_note_with_a_bad_run_id_already_gone_is_no_trouble(tmp_path, monkeypatch, caplog):
    import json
    import socket

    from fabric_desktop import schedule_service

    note = tmp_path / "r-not-a-run-id.json"
    note.write_text(json.dumps({"run_id": "not-a-run-id", "entity": "silver.orders", "pc": socket.gethostname(),
                                "pid": 2**22 + 12345}), encoding="utf-8")

    def ended(pid, identity=None):
        note.unlink()  # another run removed it meanwhile
        return False

    monkeypatch.setattr(schedule_service, "_pid_alive", ended)
    res = RunResult("r-20261101-100000-ba9876543210", "silver.orders", "ok")
    with caplog.at_level("WARNING"):
        bare(running_dir=tmp_path, run_id=res.run_id, project=project(), store=Store())._record_stopped(entity(), res)
    assert caplog.records == [] and res.steps == []


@pytest.mark.parametrize("ms, recorded", [(15 * 60 * 1000, True), (15 * 60 * 1000 - 1, False)])
def test_an_unlogged_run_is_recorded_once_its_commit_is_15_minutes_old_to_the_millisecond(monkeypatch, ms, recorded):
    class Frozen(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return dt.datetime.fromtimestamp(ms / 1000, tz)

    monkeypatch.setattr(own_module(monkeypatch, eng, "dt"), "datetime", Frozen)
    _, appended = unlogged(None)  # its one commit is at timestamp 0
    assert bool(appended) is recorded


def test_a_batch_too_big_for_memory_names_the_memory_it_needs_with_the_headroom(tmp_path, monkeypatch):
    from test_batches import DAY1, setup

    from fabric_desktop.meta import Engine, Project

    s = setup(tmp_path, "s", True)
    needed = []
    real = eng.preflight.too_big
    monkeypatch.setattr(eng.preflight, "too_big", lambda est, free: (needed.append(est.memory_bytes), real(est, free))[1])
    monkeypatch.setattr(eng.preflight, "mb", lambda n: f"<{n}>")
    engine = Engine(Project(s.root), s.store, DAY1)
    engine.batch_rows = 200
    engine.available_memory = lambda: 30_000
    res = engine.run("bronze.events")
    assert res.status == "failed" and needed, res.message
    assert f"about <{int(needed[-1] * eng.preflight.HEADROOM)}> with the steps after the read" in res.message
    assert "this machine has <30000> free" in res.message
