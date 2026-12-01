"""maintenance.py: behavior that mutation batch 539 (a re-score with --kinds all) showed the batch's test set
didn't check: Fabric's retention text, the interval readers, the log kept before OPTIMIZE and VACUUM (keep_log),
the checkpoint test after a write, the compaction lock, and relative paths. Local tables in tmp_path; nothing is
sent anywhere."""

from __future__ import annotations

import math
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pyarrow as pa
import pytest
from deltalake import DeltaTable, write_deltalake

from fabric_desktop import leases, maintenance
from tests.test_vacuum_retention_boundaries import _stamp

DAY = 86400
HOUR = 3600


def _table(uri: str, config: dict[str, str] | None = None, versions: int = 1) -> None:
    write_deltalake(uri, pa.table({"id": [0]}), configuration=config or None)
    for v in range(1, versions):
        write_deltalake(uri, pa.table({"id": [v]}), mode="overwrite")


def _log_retention(uri: str) -> str | None:
    return (DeltaTable(uri).metadata().configuration or {}).get("delta.logRetentionDuration")


# ---- retention as text and as seconds

def test_fabric_retention_is_days_and_an_hour_of_margin():
    assert maintenance.fabric_retention(7) == "7.01:00:00"
    assert maintenance.fabric_retention(30) == "30.01:00:00"


def test_check_retain_hours_takes_exactly_seven_days_of_hours_and_refuses_less():
    maintenance.check_retain_hours(168)
    maintenance.check_retain_hours(168.0)
    for hours in (167.5, 167, 24, 0):
        with pytest.raises(ValueError, match="RETAIN 168 HOURS or more"):
            maintenance.check_retain_hours(hours)


@pytest.mark.parametrize("text, seconds", [("interval 36 hours", 36 * HOUR), ("interval 1 hour", HOUR),
                                           ("interval 2 weeks", 14 * DAY), ("1 week", 7 * DAY),
                                           ("interval 3 days", 3 * DAY), ("1 day", DAY)])
def test_interval_seconds_reads_hours_days_and_weeks(text, seconds):
    assert maintenance._interval_seconds(text) == seconds


@pytest.mark.parametrize("text, seconds", [("interval 100 days", 100 * DAY), ("interval 1 day", DAY),
                                           ("interval 2 weeks", 14 * DAY), ("interval 5 hours", 5 * HOUR)])
def test_delta_rs_reads_a_plural_or_singular_unit(text, seconds):
    assert maintenance._delta_rs_seconds(text) == seconds


def test_log_seconds_keeps_a_long_retention_delta_rs_reads_and_cleans_unless_exactly_false():
    assert maintenance.log_seconds({}) == 30 * DAY
    assert maintenance.log_seconds(None) == 30 * DAY
    assert maintenance.log_seconds({"delta.logRetentionDuration": "interval 100 days"}) == 100 * DAY
    assert maintenance.log_seconds({"delta.enableExpiredLogCleanup": "false"}) == math.inf
    assert maintenance.log_seconds({"delta.enableExpiredLogCleanup": "true"}) == 30 * DAY


def test_skew_safe_days_rounds_a_millisecond_past_whole_days_up():
    now = 1_800_000_000
    now_ms = now * 1000
    # Version 1 is an hour old, but the commit after it is dated ten days and a millisecond ago (a clock behind).
    history = [{"version": 0, "timestamp": now_ms - 30 * 86_400_000}, {"version": 1, "timestamp": now_ms - 3_600_000},
               {"version": 2, "timestamp": now_ms - (10 * 86_400_000 + 1)}]
    table = SimpleNamespace(history=lambda: history)
    assert maintenance.skew_safe_days(table, 7, now) == 11


# ---- the table's own longer log retention stays

def test_set_retention_keeps_the_tables_own_longer_log_retention_and_raises_a_shorter_one(tmp_path):
    long_ = str(tmp_path / "long")
    _table(long_, {"delta.logRetentionDuration": "interval 100 days"})
    assert maintenance.set_retention(long_, 7) is True
    config = DeltaTable(long_).metadata().configuration
    assert config["delta.logRetentionDuration"] == "interval 100 days"
    assert config["delta.deletedFileRetentionDuration"] == "interval 7 days"
    short = str(tmp_path / "short")
    _table(short, {"delta.logRetentionDuration": "interval 1 days"})
    assert maintenance.set_retention(short, 7) is True
    assert _log_retention(short) == "interval 30 days"


# ---- keep_log: the log a version current in the history kept is read from

def _dated(uri: str, ages: list[float], config: dict[str, str], checkpoints: list[int], now: float) -> None:
    """Version v overwrites the one before and is dated ``ages[v]`` seconds before ``now`` (its commitInfo and
    its file); each version in ``checkpoints`` gets a checkpoint of that date."""
    _table(uri, config, len(ages))
    for v, age in enumerate(ages):
        _stamp(uri, v, age, now)
        if v in checkpoints:
            DeltaTable(uri, version=v).create_checkpoint()
            os.utime(Path(uri) / "_delta_log" / f"{v:020d}.checkpoint.parquet", (now - age, now - age))


def test_keep_log_reads_back_to_the_checkpoint_before_the_version_current_at_the_start(tmp_path):
    now = time.time()
    # A checkpoint at every version: the log from version 1 (current 7 days ago) on is enough, 30 days.
    every = str(tmp_path / "every")
    _dated(every, [100 * DAY, 10 * DAY, DAY], {"delta.logRetentionDuration": "interval 3 days"}, [0, 1, 2], now)
    assert maintenance.keep_log(every, maintenance.retention_hours(7), now=now) is True
    assert _log_retention(every) == "interval 30 days"
    # Only the newest version has a checkpoint: version 1 is read from version 0's commit on, 100 days old.
    newest = str(tmp_path / "newest")
    _dated(newest, [100 * DAY, 10 * DAY, DAY], {"delta.logRetentionDuration": "interval 3 days"}, [2], now)
    assert maintenance.keep_log(newest, maintenance.retention_hours(7), now=now) is True
    assert _log_retention(newest) == "interval 120 days"


def test_keep_log_counts_a_version_just_before_the_start_as_outside_it(tmp_path):
    now = time.time()
    uri = str(tmp_path / "t")
    # Version 1 is dated half a second before the hour kept starts, so it was current then, and version 0 isn't needed.
    _dated(uri, [100 * DAY, HOUR + 0.5, 10], {"delta.logRetentionDuration": "interval 1 days"}, [0, 1, 2], now)
    assert maintenance.keep_log(uri, 1, now=now) is True
    assert _log_retention(uri) == "interval 30 days"


def test_keep_log_with_log_cleanup_off_changes_nothing(tmp_path):
    uri = str(tmp_path / "t")
    _table(uri, {"delta.enableExpiredLogCleanup": "false", "delta.logRetentionDuration": "interval 1 days"}, 2)
    assert maintenance.keep_log(uri, maintenance.retention_hours(7)) is False
    assert DeltaTable(uri).version() == 1


# ---- the hooks and after_write

def test_the_commit_hooks():
    assert maintenance.KEEP_LOG.create_checkpoint is False
    assert maintenance.KEEP_LOG.cleanup_expired_logs is False
    assert maintenance.WRITE_HOOKS.create_checkpoint is True
    assert maintenance.WRITE_HOOKS.cleanup_expired_logs is False


def test_a_property_commit_with_keep_log_writes_no_checkpoint(tmp_path):
    uri = str(tmp_path / "t")
    _table(uri, {"delta.checkpointInterval": "1"})
    DeltaTable(uri).alter.set_table_properties({"delta.appendOnly": "false"}, post_commithook_properties=maintenance.KEEP_LOG)
    assert not (Path(uri) / "_delta_log" / f"{1:020d}.checkpoint.parquet").exists()


@pytest.mark.parametrize("config, before, after, expected", [
    ({}, None, 0, False), ({}, 0, 1, False), ({}, 98, 99, True), ({"delta.checkpointInterval": "1"}, 5, 5, False),
    ({"delta.checkpointInterval": "1"}, 0, 1, True), ({"delta.checkpointInterval": "10"}, 10, 12, False),
    ({"delta.checkpointInterval": "10"}, 7, 9, True), ({"delta.checkpointInterval": "abc"}, 0, 1, True),
    ({"delta.checkpointInterval": "0"}, 0, 1, True), ({"delta.checkpointInterval": "-3"}, 0, 1, True)])
def test_checkpoints_between(config, before, after, expected):
    assert maintenance.checkpoints_between(config, before, after) is expected


def test_after_write_does_nothing_without_a_checkpoint_or_with_log_cleanup_off(tmp_path):
    plain = str(tmp_path / "plain")
    _table(plain, None, 2)
    assert maintenance.after_write(plain, 0, DeltaTable(plain)) is False
    off = str(tmp_path / "off")
    _table(off, {"delta.checkpointInterval": "1", "delta.enableExpiredLogCleanup": "false"}, 2)
    assert maintenance.after_write(off, 0, DeltaTable(off)) is False
    on = str(tmp_path / "on")
    _table(on, {"delta.checkpointInterval": "1"}, 2)
    assert maintenance.after_write(on, 0, DeltaTable(on)) is True


# ---- the compaction lock

def test_a_onelake_address_is_its_own_lock_key_in_lower_case():
    assert maintenance._lock_key("abfss://WS@onelake.dfs.fabric.microsoft.com/LH/Tables/T/") == \
        "abfss://ws@onelake.dfs.fabric.microsoft.com/lh/tables/t"


def test_while_the_lock_is_held_another_thread_is_refused_and_the_holder_goes_straight_in(tmp_path):
    uri = str(tmp_path / "t")
    seen: list[BaseException | None] = []

    def other() -> None:
        try:
            with maintenance.compaction_lock(uri, wait=0):
                seen.append(None)
        except leases.LeaseBusy as exc:
            seen.append(exc)

    with maintenance.compaction_lock(uri, wait=0):
        with maintenance.compaction_lock(uri, wait=0):  # the holder again
            pass
        worker = threading.Thread(target=other)
        worker.start()
        worker.join()
    assert isinstance(seen[0], leases.LeaseBusy)
    with maintenance.compaction_lock(uri, wait=0):  # free again
        pass


def test_a_file_lock_held_by_another_process_is_busy(tmp_path, monkeypatch):
    @contextmanager
    def held(path, timeout):
        raise TimeoutError("held")
        yield

    monkeypatch.setattr(leases, "_file_lock", held)
    entered = []
    with pytest.raises(leases.LeaseBusy, match="another process on this PC"):
        with maintenance.compaction_lock(str(tmp_path / "t"), wait=0):
            entered.append(True)
    assert entered == []


def test_compact_lets_a_vacuum_failure_that_isnt_a_held_file_through(tmp_path, monkeypatch):
    uri = str(tmp_path / "t")
    _table(uri, None, 2)

    def broken(self, **kwargs):
        raise OSError("the disk went away")

    monkeypatch.setattr(DeltaTable, "vacuum", broken)
    with pytest.raises(OSError, match="the disk went away"):
        maintenance.compact_local(uri)


# ---- paths relative to the table

def test_relative_to_table_reads_a_windows_file_url_and_leaves_other_paths_alone():
    assert maintenance.relative_to_table("C:/data/t", "file:///C:/data/t/part-1.parquet") == "part-1.parquet"
    assert maintenance.relative_to_table("C:/data/t", "/elsewhere/part-1.parquet") == "/elsewhere/part-1.parquet"
    assert maintenance.relative_to_table("C:/data/t", "part-1.parquet") == "part-1.parquet"


def test_check_retain_hours_says_the_days_in_hours():
    with pytest.raises(ValueError, match=r"at least 7 days \(168 hours\) of history"):
        maintenance.check_retain_hours(100)


def test_keep_log_rounds_up_to_whole_30_days_from_the_oldest_log_file_and_a_day_to_spare(tmp_path):
    now = float(int(time.time()))  # whole seconds, so the files' dates are exact
    uri = str(tmp_path / "t")
    # No checkpoint before version 1, so its log reads from version 0's commit: 29 days and the day to spare is 30.
    _dated(uri, [29 * DAY, 10 * DAY, DAY], {"delta.logRetentionDuration": "interval 3 days"}, [2], now)
    assert maintenance.keep_log(uri, maintenance.retention_hours(7), now=now) is True
    assert _log_retention(uri) == "interval 30 days"


def test_keep_log_keeps_the_tables_own_longer_retention_that_delta_rs_cant_read(tmp_path):
    now = time.time()
    uri = str(tmp_path / "t")
    # delta-rs reads "INTERVAL 200 DAYS" as its 30-day default, and the log back to version 0 needs 120 days;
    # Spark reads 200 days, which stays.
    _dated(uri, [100 * DAY, 10 * DAY, DAY], {"delta.logRetentionDuration": "INTERVAL 200 DAYS"}, [2], now)
    assert maintenance.keep_log(uri, maintenance.retention_hours(7), now=now) is True
    assert _log_retention(uri) == "interval 200 days"


# ---- a stopped run's leftovers

def test_a_file_only_an_old_commit_names_is_never_counted_once_the_checkpoint_drops_its_removal(tmp_path):
    uri = str(tmp_path / "t")
    _table(uri, {"delta.deletedFileRetentionDuration": "interval 1 hours"}, 2)
    _stamp(uri, 0, 3 * DAY)
    _stamp(uri, 1, 2 * DAY)
    DeltaTable(uri).create_checkpoint()  # version 0's file's removal is past the retention, so it isn't in it
    since = time.time() - 60
    for p in Path(uri).glob("*.parquet"):
        os.utime(p, (since + 1, since + 1))  # touched after the run started (a sync client, a scan)
    found = maintenance.stopped_run_leftovers(uri, since)
    assert found == {"files": [], "bytes": 0, "refused": None}


def test_only_the_last_20_commits_are_read_for_one_after_the_run_started(tmp_path):
    uri = str(tmp_path / "t")
    _table(uri, None, 21)
    since = time.time() - 60
    _stamp(uri, 0, 0)  # the oldest commit's clock says after the start; the 20 after it say before
    for v in range(1, 21):
        _stamp(uri, v, 3600)
    found = maintenance.stopped_run_leftovers(uri, since)
    assert found["refused"] is None


def test_vorder_files_reads_the_newest_files_footers_first(tmp_path):
    import json

    import pyarrow.parquet as pq

    uri = str(tmp_path / "t")
    write_deltalake(uri, pa.table({"id": [0]}))
    write_deltalake(uri, pa.table({"id": [1]}), mode="append")
    log = Path(uri) / "_delta_log"
    paths = sorted(json.loads(line)["add"]["path"] for v in (0, 1)
                   for line in (log / f"{v:020d}.json").read_text().splitlines() if '"add"' in line)
    low, high = paths
    # The file whose name sorts first is the newest, and only it is V-Ordered.
    for v in (0, 1):
        commit = log / f"{v:020d}.json"
        lines = []
        for line in commit.read_text().splitlines():
            action = json.loads(line)
            if "add" in action:
                action["add"]["modificationTime"] = 2_000_000_000_000 if action["add"]["path"] == low else 1_000_000_000_000
            lines.append(json.dumps(action))
        commit.write_bytes(("\n".join(lines) + "\n").encode())
    data = pq.read_table(Path(uri) / low)
    pq.write_table(data.replace_schema_metadata({maintenance.VORDER_KEY: b"true"}), Path(uri) / low)
    assert maintenance.vorder_files(uri, limit=1) == {"files": 2, "checked": 1, "v_ordered": 1}
    assert maintenance.vorder_files(uri) == {"files": 2, "checked": 2, "v_ordered": 1}


def test_set_retention_writes_a_long_retention_delta_rs_cant_read_in_words_it_reads(tmp_path):
    shouting = str(tmp_path / "shouting")
    _table(shouting, {"delta.logRetentionDuration": "INTERVAL 100 DAYS"})  # delta-rs reads it as 30 days
    assert maintenance.set_retention(shouting, 7) is True
    assert _log_retention(shouting) == "interval 100 days"
    singular = str(tmp_path / "singular")
    _table(singular, {"delta.logRetentionDuration": "interval 100 day"})  # delta-rs reads it as written
    maintenance.set_retention(singular, 7)
    assert _log_retention(singular) == "interval 100 day"


def test_log_seconds_for_words_delta_rs_cant_read_is_the_shorter_of_them_and_30_days():
    assert maintenance.log_seconds({"delta.logRetentionDuration": "INTERVAL 2 DAYS"}) == 2 * DAY
    assert maintenance.log_seconds({"delta.logRetentionDuration": "INTERVAL 100 DAYS"}) == 30 * DAY


def test_after_write_that_cant_look_after_the_log_says_so_and_doesnt_fail(caplog):
    class Broken:
        def metadata(self):
            raise OSError("the log can't be read")

    assert maintenance.after_write("C:/nowhere/t", 0, Broken()) is False
    assert "left as it is until its next checkpoint" in caplog.text


def test_after_write_keeps_the_log_for_the_longest_history_kept(tmp_path):
    now = time.time()
    ages = [100 * DAY, 40 * DAY, DAY]
    for name, extra, days in (("layer", {}, 60), ("own", {"delta.deletedFileRetentionDuration": "interval 60 days"}, None)):
        uri = str(tmp_path / name)
        _dated(uri, ages, {"delta.checkpointInterval": "1", "delta.logRetentionDuration": "interval 3 days"} | extra,
               [0, 1, 2], now)
        # 60 days back, version 0 was current, so the log is kept from its checkpoint, 100 days old, on.
        assert maintenance.after_write(uri, 1, DeltaTable(uri), days=days) is True
        assert _log_retention(uri) == "interval 120 days", name


def test_a_file_at_the_decoded_spelling_of_a_removed_files_name_is_never_counted(tmp_path):
    uri = str(tmp_path / "t")
    write_deltalake(uri, pa.table({"id": [0], "region": ["North America"]}), partition_by=["region"])
    write_deltalake(uri, pa.table({"id": [1], "region": ["North America"]}), partition_by=["region"], mode="overwrite")
    for v in (0, 1):
        _stamp(uri, v, HOUR)
    removed = [maintenance.relative_to_table(uri, p) for p in
               DeltaTable(uri).vacuum(retention_hours=0, dry_run=True, enforce_retention_duration=False)]
    assert len(removed) == 1 and "%20" in removed[0]  # its folder's name on disk is escaped
    since = time.time() - 60
    decoded = Path(uri) / removed[0].replace("%20", " ")  # the same name, unescaped: another file
    decoded.parent.mkdir(parents=True, exist_ok=True)
    decoded.write_bytes(b"x" * 10)
    found = maintenance.stopped_run_leftovers(uri, since)
    assert found == {"files": [], "bytes": 0, "refused": None}
