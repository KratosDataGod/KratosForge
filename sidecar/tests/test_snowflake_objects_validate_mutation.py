"""Kill tests for snowflake_objects_validate.py (mutation testing batch 628).

Each test pins one rule the module's other tests left open: a limit's exact value, a message a
mutant could drop, or a branch whose result the other tests didn't look at."""

from __future__ import annotations

from fabric_desktop import snowflake_objects_validate as sov
from fabric_desktop.snowflake_objects_validate import ERROR, WARNING, validate


def one(sql: str) -> sov.Result:
    results = validate(sql)
    assert len(results) == 1, [r.text for r in results]
    return results[0]


def errors(result: sov.Result) -> list[str]:
    return [f.message for f in result.findings if f.severity == ERROR]


def warnings(result: sov.Result) -> list[str]:
    return [f.message for f in result.findings if f.severity == WARNING]


def test_a_clone_has_options_only_when_something_follows_its_source():
    assert "CLONE_OPTIONS" not in one("CREATE TASK t CLONE s").properties
    assert one("CREATE TASK t CLONE s AT (OFFSET => -60)").properties["CLONE_OPTIONS"] == "AT (OFFSET => -60)"


def test_alter_task_is_not_read_as_a_create():
    result = one("ALTER TASK t SUSPEND")
    assert result.kind == "other" and result.name == ""
    assert errors(result)[0].startswith("This check reads CREATE TASK, CREATE STREAM and CREATE DYNAMIC TABLE")


def test_or_alter_and_or_replace_are_flags_only_when_written():
    assert one("CREATE TASK t WAREHOUSE = wh AS SELECT 1").properties["flags"] == []
    assert one("CREATE OR ALTER TASK t WAREHOUSE = wh AS SELECT 1").properties["flags"] == ["OR ALTER"]
    assert one("CREATE OR REPLACE TASK t WAREHOUSE = wh AS SELECT 1").properties["flags"] == ["OR REPLACE"]


def test_a_task_has_a_when_property_only_when_it_has_a_when():
    assert "WHEN" not in one("CREATE TASK t WAREHOUSE = wh AS SELECT 1").properties
    task = one("CREATE TASK t WAREHOUSE = wh WHEN SYSTEM$STREAM_HAS_DATA('s') AS SELECT 1")
    assert task.properties["WHEN"] == "SYSTEM$STREAM_HAS_DATA('s')"


def test_a_cron_time_zone_is_checked_against_the_known_zones():
    unknown = one("CREATE TASK t WAREHOUSE = wh SCHEDULE = 'USING CRON 0 9 * * * Mars/Base' AS SELECT 1")
    assert warnings(unknown) == [("Mars/Base isn't a time zone this PC knows. Use an IANA time zone name, such as "
                                 "UTC or America/Los_Angeles.")]
    known = one("CREATE TASK t WAREHOUSE = wh SCHEDULE = 'USING CRON 0 9 * * * UTC' AS SELECT 1")
    assert known.findings == []


def test_copy_grants_on_a_stream_is_a_clause_only_when_written():
    assert one("CREATE STREAM s COPY GRANTS ON TABLE t").properties["COPY GRANTS"] == "TRUE"
    plain = one("CREATE STREAM s ON TABLE t")
    assert "COPY GRANTS" not in plain.properties and plain.properties["source"] == "t"


def test_a_dynamic_table_has_columns_only_when_it_lists_them():
    listed = one("CREATE DYNAMIC TABLE d (a, b) TARGET_LAG = '1 hour' WAREHOUSE = wh AS SELECT 1 a, 2 b")
    assert listed.properties["columns"] == "a, b"
    assert "columns" not in one("CREATE DYNAMIC TABLE d TARGET_LAG = '1 hour' WAREHOUSE = wh AS SELECT 1").properties


def test_refresh_using_ends_a_dynamic_table_read_from_tokens():
    result = one("CREATE DYNAMIC TABLE d TARGET_LAG = '2 days' WAREHOUSE = wh REFRESH_MODE = CUSTOM_INCREMENTAL "
                 "REFRESH USING (INSERT INTO d SELECT 1)")
    assert result.properties["parsed_by"] == "tokens"
    assert result.properties["REFRESH USING"] == "INSERT INTO d SELECT 1"
    assert "AS" not in result.properties
    assert errors(result) == []


def test_a_bad_refresh_mode_lists_the_modes_with_or():
    result = one("CREATE DYNAMIC TABLE d TARGET_LAG = '90 seconds' WAREHOUSE = wh REFRESH_MODE = bad AS SELECT 1")
    assert errors(result) == [("REFRESH_MODE is bad, and Snowflake takes ADAPTIVE, AUTO, CUSTOM_INCREMENTAL, FULL or "
                              "INCREMENTAL. Use one of those.")]


def test_target_lag_is_counted_in_seconds_for_each_unit():
    for lag, seconds in (("90 seconds", 90), ("2 minutes", 120), ("1 hour", 3600), ("2 days", 172_800)):
        result = one(f"CREATE DYNAMIC TABLE d TARGET_LAG = '{lag}' WAREHOUSE = wh AS SELECT 1")
        assert result.properties["target_lag_seconds"] == seconds, lag


def test_a_result_and_its_findings_come_back_as_plain_data():
    result = one("CREATE STREAM s")
    data = result.to_dict()
    assert data["findings"] == [{"severity": f.severity, "message": f.message} for f in result.findings]
    assert data["findings"] and all(isinstance(f, dict) for f in data["findings"])


def test_a_names_last_part_resolves_like_snowflake():
    assert sov._Name(("db", "t"), (False, False)).last == "T"
    assert sov._Name(("db", "t"), (False, True)).last == "t"


def test_a_task_number_in_quotes_is_not_a_whole_number():
    result = one("CREATE TASK t WAREHOUSE = wh TASK_AUTO_RETRY_ATTEMPTS = '4' AS SELECT 1")
    assert "TASK_AUTO_RETRY_ATTEMPTS takes a whole number. Write it without quotes." in errors(result)


def _cron(fields: str) -> sov.Result:
    return one(f"CREATE TASK t WAREHOUSE = wh SCHEDULE = 'USING CRON {fields} UTC' AS SELECT 1")


def test_cron_fields_take_their_documented_ranges_and_l_only_where_allowed():
    assert _cron("0 9 31 * *").findings == [] and _cron("0 9 * 1 *").findings == []
    assert _cron("0 9 L * L").findings == []
    assert errors(_cron("0 9 32 * *")) == [("The cron day of month field '32' is outside 1 to 31. Use values in that "
                                           "range.")]
    assert errors(_cron("0 9 * 0 *")) == ["The cron month field '0' is outside 1 to 12. Use values in that range."]
    for fields, label in (("L 9 * * *", "minute"), ("0 L * * *", "hour"), ("0 9 * L *", "month")):
        assert errors(_cron(fields))[0].startswith(f"The cron {label} field 'L' isn't one Snowflake reads."), fields


def test_a_cron_range_from_high_to_low_gets_a_warning_and_others_none():
    assert warnings(_cron("0 9 * * 5-3"))[0].startswith("The cron day of week field '5-3' has a range that runs from "
                                                        "high to low")
    assert _cron("0 9 * * 3-5").findings == []
    assert _cron("0 9 * * 5").findings == []


def test_target_completion_interval_takes_its_documented_edges():
    def interval(value: str) -> list[str]:
        result = one(f"CREATE TASK t TARGET_COMPLETION_INTERVAL = '{value}' WHEN SYSTEM$STREAM_HAS_DATA('s') "
                     "AS SELECT 1")
        return [m for m in errors(result) if m.startswith("TARGET_COMPLETION_INTERVAL")]

    for good in ("10 SECONDS", "86400 SECONDS", "1 MINUTE", "1440 MINUTES", "1 HOUR", "24 HOURS"):
        assert interval(good) == [], good
    for bad in ("9 SECONDS", "86401 SECONDS", "0 MINUTES", "1441 MINUTES", "0 HOURS", "25 HOURS"):
        assert len(interval(bad)) == 1 and "is outside Snowflake's documented range" in interval(bad)[0], bad


def test_a_tag_without_with_is_read():
    result = one("CREATE STREAM s ON TABLE t TAG (cost = 'x')")
    assert result.properties["TAG"] == "cost = 'x'"
    assert errors(result) == []


def test_a_finding_is_a_fixed_value():
    finding = sov.Finding(ERROR, "x")
    assert hash(finding) == hash(sov.Finding(ERROR, "x"))
    try:
        finding.message = "y"  # type: ignore[misc]
    except AttributeError:
        pass
    assert finding.message == "x"


def test_a_task_with_more_than_64_words_before_its_as_splits_its_scripting_block():
    # Today's behaviour, pinned: the splitter looks at a statement's first 64 words only to find a task's AS, so
    # a task with more words than that before AS has its BEGIN ... END block cut at the semicolons inside it.
    # This is a bug (see docs/quality/mutation/batch-628.md, "Bugs found"); when it is fixed, this becomes one task.
    head = "CREATE TASK t WAREHOUSE = wh SCHEDULE = '5 MINUTES' "
    body = " AS BEGIN SELECT 1; SELECT 2; END"
    words_63 = " ".join(f"P{i} = 1" for i in range(18))  # AS is the 64th word
    words_64 = "P0 = -1 " + " ".join(f"P{i} = 1" for i in range(1, 18))  # AS is the 65th word
    assert [r.kind for r in validate(head + words_63 + body)] == ["task"]
    assert [r.kind for r in validate(head + words_64 + body)] == ["task", "other", "other"]


def test_cluster_by_on_a_dynamic_table_read_by_sqlglot_is_a_clause():
    result = one("CREATE DYNAMIC TABLE d TARGET_LAG = '1 hour' WAREHOUSE = wh CLUSTER BY (a) AS SELECT 1 a")
    assert result.properties["parsed_by"] == "sqlglot"
    assert result.properties["CLUSTER BY"] == "a"


def test_a_number_is_not_a_name():
    result = one("CREATE TASK 123 WAREHOUSE = wh AS SELECT 1")
    assert result.name == ""
    assert errors(result)[0].startswith("The task name 123 isn't a valid Snowflake identifier.")


def test_a_string_reading_as_does_not_count_as_the_tasks_as():
    results = validate("CREATE TASK t WAREHOUSE = wh SCHEDULE = '5 MINUTES' COMMENT = 'as' AS BEGIN SELECT 1; "
                       "SELECT 2; END")
    assert [r.kind for r in results] == ["task"]
    assert results[0].properties["AS"] == "BEGIN SELECT 1; SELECT 2; END"


def test_a_cron_schedule_with_no_fields_is_read_as_cron():
    result = one("CREATE TASK t WAREHOUSE = wh SCHEDULE = 'USING CRON' AS SELECT 1")
    assert errors(result)[0].startswith("SCHEDULE's cron expression has 0 fields")


def test_copy_grants_after_a_streams_source_is_a_clause():
    result = one("CREATE STREAM s ON TABLE t COPY GRANTS")
    assert result.properties["COPY GRANTS"] == "TRUE"
    assert errors(result) == []


def test_a_dynamic_tables_comment_and_copy_grants_read_by_sqlglot_are_kept():
    commented = one("CREATE DYNAMIC TABLE d TARGET_LAG = '1 hour' WAREHOUSE = wh COMMENT = 'x' AS SELECT 1")
    assert commented.properties["parsed_by"] == "sqlglot" and commented.properties["COMMENT"] == "x"
    grants = one("CREATE OR REPLACE DYNAMIC TABLE d COPY GRANTS TARGET_LAG = '1 hour' WAREHOUSE = wh AS SELECT 1")
    assert grants.properties["parsed_by"] == "sqlglot" and grants.properties["COPY GRANTS"] == "TRUE"
    assert "CopyGrantsProperty" not in grants.properties


def test_a_scripting_block_after_another_statement_stays_whole():
    results = validate("CREATE STREAM s ON TABLE t; BEGIN SELECT 1; SELECT 2; END")
    assert [r.text for r in results] == ["CREATE STREAM s ON TABLE t", "BEGIN SELECT 1; SELECT 2; END"]


def test_a_qualified_predecessor_finds_a_task_created_by_its_last_part():
    _a, b = validate("CREATE TASK a WAREHOUSE = wh SCHEDULE = '5 MINUTES' AS SELECT 1; "
                     "CREATE TASK b WAREHOUSE = wh AFTER db.sch.a AS SELECT 1")
    assert not any("isn't created in these statements" in m for m in warnings(b))


def test_a_two_task_cycle_is_named_in_the_order_it_was_found():
    a, b = validate("CREATE TASK a WAREHOUSE = wh AFTER b AS SELECT 1; CREATE TASK b WAREHOUSE = wh AFTER a AS SELECT 1")
    message = ("Tasks b and a form a cycle through AFTER, and a task graph can't loop. Remove one of those AFTER "
               "links.")
    assert errors(a) == [message] and errors(b) == [message]


def test_a_cycle_of_eleven_tasks_names_ten_and_counts_the_rest():
    names = [f"t{i:02d}" for i in range(11)]
    sql = "; ".join(f"CREATE TASK {n} WAREHOUSE = wh AFTER {names[(i + 1) % 11]} AS SELECT 1" for i, n in enumerate(names))
    first = validate(sql)[0]
    assert errors(first) == [("Tasks t10, t09, t08, t07, t06, t05, t04, t03, t02, t01 and 1 more form a cycle "
                             "through AFTER, and a task graph can't loop. Remove one of those AFTER links.")]


def test_every_part_of_a_name_is_held_to_255_characters():
    result = one(f"CREATE TASK db.{'x' * 256} WAREHOUSE = wh AS SELECT 1")
    assert errors(result) == [("The task name has a part longer than 255 characters, which Snowflake doesn't allow. "
                              "Shorten it.")]


def test_a_begin_after_as_is_a_block_only_in_a_create_task():
    results = validate("CREATE OR REPLACE SECURE VIEW task AS BEGIN SELECT 1; SELECT 2; END")
    assert [r.text for r in results] == ["CREATE OR REPLACE SECURE VIEW task AS BEGIN SELECT 1", "SELECT 2", "END"]


def test_a_case_inside_a_tasks_block_keeps_the_block_whole():
    results = validate("CREATE TASK t WAREHOUSE = wh SCHEDULE = '5 MINUTES' AS BEGIN SELECT CASE WHEN 1 = 1 THEN 1 "
                       "END; SELECT 2; END")
    assert [r.kind for r in results] == ["task"]
    assert results[0].properties["AS"] == "BEGIN SELECT CASE WHEN 1 = 1 THEN 1 END; SELECT 2; END"


def test_a_begin_at_the_very_end_and_begin_transaction_are_read():
    assert one("CREATE TASK t WAREHOUSE = wh AS BEGIN").properties["AS"] == "BEGIN"
    results = validate("BEGIN TRANSACTION; CREATE STREAM s ON TABLE t")
    assert [r.text for r in results] == ["BEGIN TRANSACTION", "CREATE STREAM s ON TABLE t"]


def test_cron_month_and_day_names_cover_their_whole_range():
    assert _cron("0 9 * JAN-DEC SUN-SAT").findings == []


def test_a_bad_cron_field_mentions_names_only_where_the_field_takes_them():
    assert errors(_cron("X 9 * * *")) == [("The cron minute field 'X' isn't one Snowflake reads. Use numbers from 0 to "
                                          "59, *, ranges with a hyphen, lists with commas or steps with a slash.")]
    assert errors(_cron("0 9 * X *")) == [("The cron month field 'X' isn't one Snowflake reads. Use numbers from 1 to "
                                          "12, names, *, ranges with a hyphen, lists with commas or steps with a "
                                          "slash.")]


def test_immutable_without_where_is_an_unknown_property():
    result = one("CREATE DYNAMIC TABLE d TARGET_LAG = '2 days' WAREHOUSE = wh IMMUTABLE = 1 "
                 "REFRESH_MODE = CUSTOM_INCREMENTAL REFRESH USING (INSERT INTO d SELECT 1)")
    assert errors(result) == [("IMMUTABLE isn't a CREATE DYNAMIC TABLE property. Check its spelling against "
                              "Snowflake's CREATE DYNAMIC TABLE reference.")]


def test_a_root_only_option_on_a_child_task_names_it_a_child():
    _a, b = validate("CREATE TASK a WAREHOUSE = wh SCHEDULE = '5 MINUTES' AS SELECT 1; "
                     "CREATE TASK b WAREHOUSE = wh AFTER a TASK_AUTO_RETRY_ATTEMPTS = 2 AS SELECT 1")
    assert errors(b) == [("TASK_AUTO_RETRY_ATTEMPTS can be set only on a root task, and this is a child task. Set it "
                         "on the root task instead.")]


def test_a_cycle_that_a_root_leads_into_is_found():
    a, b, c = validate("CREATE TASK a WAREHOUSE = wh AFTER b AS SELECT 1; CREATE TASK b WAREHOUSE = wh AFTER c AS "
                       "SELECT 1; CREATE TASK c WAREHOUSE = wh AFTER b AS SELECT 1")
    message = "Tasks c and b form a cycle through AFTER, and a task graph can't loop. Remove one of those AFTER links."
    assert errors(a) == [] and errors(b) == [message] and errors(c) == [message]


def test_a_task_after_itself_is_named_once():
    assert errors(one("CREATE TASK t WAREHOUSE = wh AFTER t AS SELECT 1")) == [
        "Task t names itself in AFTER, and a task graph can't loop. Remove it from its own AFTER."]


def test_a_dynamic_table_property_in_brackets_keeps_its_text():
    result = one("CREATE DYNAMIC TABLE d TARGET_LAG = '1 hour' WAREHOUSE = wh DATA_RETENTION_TIME_IN_DAYS = (1) "
                 "AS SELECT 1")
    assert result.properties["parsed_by"] == "sqlglot"
    assert result.properties["DATA_RETENTION_TIME_IN_DAYS"] == "(1)"


def test_a_dynamic_table_read_from_tokens_with_no_as_needs_one():
    result = one("CREATE DYNAMIC TABLE d TARGET_LAG = '1 hour' WAREHOUSE = wh INITIALIZE = ON_SCHEDULE REQUIRE USER")
    assert result.properties["parsed_by"] == "tokens" and "AS" not in result.properties
    assert errors(result) == ["A dynamic table needs AS followed by the query that defines it. Add AS and a SELECT."]


def test_two_finalizers_are_named_by_the_first_ones_finalize():
    _r, f1, f2 = validate("CREATE TASK r WAREHOUSE = wh SCHEDULE = '5 MINUTES' AS SELECT 1; "
                          "CREATE TASK f1 WAREHOUSE = wh FINALIZE = r AS SELECT 1; "
                          "CREATE TASK f2 WAREHOUSE = wh FINALIZE = db.sch.r AS SELECT 1")
    message = "Root task r has 2 finalizer tasks, and Snowflake allows one. Keep one FINALIZE for it."
    assert errors(f1) == [message] and errors(f2) == [message]


def test_task_graph_limits_take_their_edge_values():
    root = "CREATE TASK r WAREHOUSE = wh SCHEDULE = '5 MINUTES' AS SELECT 1"
    parents = [f"CREATE TASK p{i} WAREHOUSE = wh SCHEDULE = '5 MINUTES' AS SELECT 1" for i in range(100)]
    child = "CREATE TASK c WAREHOUSE = wh AFTER " + ", ".join(f"p{i}" for i in range(100)) + " AS SELECT 1"
    *_, last = validate("; ".join([*parents, child]))
    assert errors(last) == []
    kids = [f"CREATE TASK k{i} WAREHOUSE = wh AFTER r AS SELECT 1" for i in range(100)]
    first = validate("; ".join([root, *kids]))[0]
    assert errors(first) == []
    chain = ["CREATE TASK t0 WAREHOUSE = wh SCHEDULE = '5 MINUTES' AS SELECT 1"] + [
        f"CREATE TASK t{i} WAREHOUSE = wh AFTER t{i - 1} AS SELECT 1" for i in range(1, sov.MAX_GRAPH_TASKS)]
    assert all(errors(r) == [] for r in validate("; ".join(chain)))


def test_a_name_part_of_exactly_255_characters_is_allowed():
    assert errors(one(f"CREATE TASK {'x' * 255} WAREHOUSE = wh AS SELECT 1")) == []


def test_task_numbers_take_their_edge_values():
    for n in (0, 30):
        result = one(f"CREATE TASK t WAREHOUSE = wh SCHEDULE = '5 MINUTES' TASK_AUTO_RETRY_ATTEMPTS = {n} AS SELECT 1")
        assert errors(result) == [], n


def test_a_cycle_of_ten_tasks_names_them_all():
    names = [f"t{i:02d}" for i in range(10)]
    sql = "; ".join(f"CREATE TASK {n} WAREHOUSE = wh AFTER {names[(i + 1) % 10]} AS SELECT 1" for i, n in enumerate(names))
    assert errors(validate(sql)[0]) == [("Tasks t09, t08, t07, t06, t05, t04, t03, t02, t01 and t00 form a cycle "
                                        "through AFTER, and a task graph can't loop. Remove one of those AFTER links.")]


def test_cron_fields_take_their_low_and_high_values():
    assert _cron("0 0 1 1 0").findings == []
    assert _cron("59 23 31 12 6").findings == []
    assert _cron("0 9 * * 3-3").findings == []
