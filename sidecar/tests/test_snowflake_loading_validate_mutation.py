"""Kill tests for snowflake_loading_validate.py (mutation testing batch 627).

Each test pins one rule the module's other tests left open: a limit's exact value, a message a
mutant could drop, or a branch whose result the other tests didn't look at."""

from __future__ import annotations

from fabric_desktop import snowflake_loading_validate as slv
from fabric_desktop.snowflake_loading_validate import ERROR, WARNING, validate


def one(sql: str) -> slv.Result:
    results = validate(sql)
    assert len(results) == 1, [r.text for r in results]
    return results[0]


def errors(result: slv.Result) -> list[str]:
    return [f.message for f in result.findings if f.severity == ERROR]


def warnings(result: slv.Result) -> list[str]:
    return [f.message for f in result.findings if f.severity == WARNING]


def test_sql_one_character_past_a_million_is_not_read():
    assert slv.MAX_SQL == 1_000_000
    result = one("x" * 1_000_001)
    assert result.kind == "other" and result.text == ""
    assert errors(result) == [("This SQL is longer than 1,000,000 characters, more than this check reads. "
                              "Check it in smaller parts.")]


def test_sql_of_exactly_a_million_characters_is_read():
    result = one("x" * 1_000_000)
    assert not any("longer than" in m for m in errors(result))


def test_an_unclosed_files_list_is_an_error_that_names_it():
    result = one("COPY INTO t FROM @s FILES = ('a'")
    assert "FILES opens a parenthesis that isn't closed. Close it." in errors(result)


def test_the_aws_key_pair_rule_is_for_s3_stages_only():
    pair = "AWS_KEY_ID and AWS_SECRET_KEY go together"
    s3 = one("CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = 'abcdefgh')")  # pragma: allowlist secret (fake key)
    assert any(m.startswith(pair) for m in errors(s3))
    azure = one("CREATE STAGE s URL = 'azure://a.blob.core.windows.net/c/' "
                "CREDENTIALS = (AWS_KEY_ID = 'abcdefgh')")  # pragma: allowlist secret (fake key)
    assert not any(m.startswith(pair) for m in errors(azure))
    assert any(m.startswith("AWS_KEY_ID isn't a credential for Microsoft Azure storage") for m in errors(azure))


def test_a_stage_whose_create_stops_early_is_not_taken_as_external():
    stage, put = validate("CREATE STAGE s FOO = 1; PUT file:///tmp/a @s")
    assert any(m.startswith("FOO isn't a CREATE STAGE parameter") for m in errors(stage))
    assert put.properties["stage_resolved"] == "in these statements"
    assert not any("works only with internal stages" in m for m in errors(put))


def test_a_secret_name_as_the_first_word_still_has_its_value_hidden():
    result = one("AWS_SECRET_KEY = 'supersecretvalue'")  # pragma: allowlist secret (fake key)
    assert result.text == "AWS_SECRET_KEY = '[removed]'"
    assert not any("supersecretvalue" in m for m in errors(result))


def test_a_format_name_with_more_after_the_name_is_an_error():
    result = one("COPY INTO t FROM @s FILE_FORMAT = (FORMAT_NAME = 'a b')")
    assert "FORMAT_NAME isn't a valid Snowflake name. Use at most database.schema.name." in errors(result)


def test_files_without_parentheses_is_an_error():
    result = one("COPY INTO t FROM @s FILES = 'a'")
    assert "FILES takes a list in parentheses. Add the parentheses." in errors(result)
    assert "FILES" not in result.properties


def test_alter_stage_is_not_read_as_a_create():
    result = one("ALTER STAGE s SET COMMENT = 'x'")
    assert result.kind == "other" and result.name == ""
    assert errors(result)[0].startswith("This check reads CREATE STAGE, CREATE FILE FORMAT, COPY INTO, PUT and GET")


def test_or_replace_is_a_flag_only_when_written():
    assert one("CREATE STAGE s").properties["flags"] == []
    assert one("CREATE OR REPLACE STAGE s").properties["flags"] == ["OR REPLACE"]
    assert one("CREATE OR ALTER STAGE s").properties["flags"] == ["OR ALTER"]


def test_an_unload_has_a_header_property_only_when_header_is_given():
    assert "HEADER" not in one("COPY INTO @s/out/ FROM t").properties
    assert one("COPY INTO @s/out/ FROM t PARTITION BY ('a') HEADER").properties["HEADER"] == "TRUE"


def test_a_stage_with_an_unknown_scheme_gets_no_cloud_rules():
    result = one("CREATE STAGE s URL = 'ftp://x/' AWS_ACCESS_POINT_ARN = 'arn' ENDPOINT = 'e'")
    assert errors(result) == [("URL uses ftp, and Snowflake reads s3, s3gov, s3china, gcs, azure and s3compat "
                              "addresses. Use one of those.")]


def test_a_whole_number_in_quotes_is_not_a_whole_number():
    result = one("PUT file:///tmp/a @s PARALLEL = '4'")
    assert "PARALLEL takes a whole number. Write it without quotes." in errors(result)


def test_enforce_length_alone_gets_no_finding_about_truncatecolumns():
    result = one("COPY INTO t FROM @s ENFORCE_LENGTH = TRUE")
    assert not any("TRUNCATECOLUMNS" in f.message for f in result.findings)


def test_a_table_stage_has_no_stage_key():
    result = one("PUT file:///tmp/a @%t")
    assert result.properties["stage_kind"] == "table"
    assert "stage_key" not in result.properties


def test_a_secret_name_with_a_bare_word_and_no_equals_hides_the_rest():
    result = one("COPY INTO t FROM 's3://b/p/' CREDENTIALS = (AWS_KEY_ID abcd) FORCE = TRUE")
    assert result.text == "COPY INTO t FROM 's3://b/p/' CREDENTIALS = (AWS_KEY_ID '[removed]'"


def test_a_format_name_with_an_unclosed_quote_is_an_error():
    result = one("COPY INTO t FROM @s FILE_FORMAT = (FORMAT_NAME = 'a\"b')")
    assert ("FORMAT_NAME can't be read as a name. Write the name, with double quotes around any part that needs "
            "them.") in errors(result)


def test_credentials_properties_hide_secret_keys_only():
    role = one("CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_ROLE = 'arn:aws:iam::1:role/r')")
    assert role.properties["CREDENTIALS"] == {"AWS_ROLE": "arn:aws:iam::1:role/r"}
    keys = one("CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = 'abcdefgh' "  # pragma: allowlist secret (fake key)
               "AWS_SECRET_KEY = 'ijklmnop')")  # pragma: allowlist secret (fake key)
    assert keys.properties["CREDENTIALS"] == {"AWS_KEY_ID": "[removed]", "AWS_SECRET_KEY": "[removed]"}


def test_known_azure_hosts_get_no_host_warning():
    for host in ("acct.blob.core.windows.net", "onelake.blob.fabric.microsoft.com"):
        result = one(f"CREATE STAGE s URL = 'azure://{host}/c/' STORAGE_INTEGRATION = i")
        assert result.findings == [], host
    other = one("CREATE STAGE s URL = 'azure://example.com/c/' STORAGE_INTEGRATION = i")
    assert any("names an Azure host other than" in m for m in warnings(other))


def test_a_file_format_definition_gets_no_load_or_unload_warning():
    result = one("CREATE FILE FORMAT f TYPE = CSV FILE_EXTENSION = 'csv' SKIP_HEADER = 1")
    assert result.findings == []


def test_options_that_fit_the_copy_direction_get_no_warning():
    load = one("COPY INTO t FROM @s FILE_FORMAT = (TYPE = CSV SKIP_HEADER = 1 COMPRESSION = GZIP)")
    unload = one("COPY INTO @s/out/ FROM t FILE_FORMAT = (TYPE = CSV FILE_EXTENSION = 'csv' COMPRESSION = GZIP)")
    for result in (load, unload):
        assert not any("applies to CSV files only when" in m for m in warnings(result))


def test_a_copy_has_a_stage_key_for_a_named_stage_only():
    assert one("COPY INTO t FROM @s").properties["stage_key"] == "S"
    table = one("COPY INTO t FROM @%t")
    assert table.properties["stage_kind"] == "table" and "stage_key" not in table.properties
    assert "stage_key" not in one("COPY INTO t FROM @~").properties


def test_a_put_to_a_named_stage_has_its_stage_key():
    assert one("PUT file:///tmp/a @s").properties["stage_key"] == "S"
    assert "stage_key" not in one("PUT file:///tmp/a @~").properties


def test_single_without_a_file_extension_gets_no_file_extension_warning():
    result = one("COPY INTO @s/out/ FROM t FILE_FORMAT = (TYPE = CSV) SINGLE = TRUE")
    assert not any("FILE_EXTENSION" in m for m in warnings(result))


def test_a_secret_value_that_looks_like_a_secret_name_is_not_read_as_a_name():
    result = one("COPY INTO t FROM 's3://b/' CREDENTIALS = (AWS_KEY_ID = AWS_TOKEN)")
    assert errors(result)[0].startswith("This statement holds AWS_KEY_ID in plain text,")


def test_a_quoted_stage_reference_that_cannot_be_read_is_an_error():
    result = one("COPY INTO t FROM '@s/a\"b'")
    assert errors(result) == ["FROM in quotes can't be read. Check the stage name and the path."]


def test_partition_by_a_column_named_partition_is_read():
    result = one("COPY INTO @s/ FROM t PARTITION BY partition")
    assert result.properties["PARTITION BY"] == "partition"
    assert errors(result) == []


def test_s3_encryption_with_no_type_and_no_master_key_needs_a_type():
    result = one("CREATE STAGE s URL = 's3://b/' STORAGE_INTEGRATION = i ENCRYPTION = (KMS_KEY_ID = 'k')")
    assert errors(result) == [("ENCRYPTION needs a TYPE. Use AWS_CSE, AWS_SSE_S3, AWS_SSE_KMS or NONE for Amazon S3 "
                              "storage.")]


def test_secret_values_followed_by_more_options_hide_only_the_values():
    result = one("COPY INTO t FROM 's3://b/' CREDENTIALS = (AWS_KEY_ID = 'abcd' "  # pragma: allowlist secret (fake key)
                 "AWS_SECRET_KEY = 'efgh') FORCE = TRUE")  # pragma: allowlist secret (fake key)
    assert result.text == ("COPY INTO t FROM 's3://b/' CREDENTIALS = (AWS_KEY_ID = '[removed]' "
                           "AWS_SECRET_KEY = '[removed]') FORCE = TRUE")


def test_a_secret_value_followed_by_a_stray_word_hides_the_rest():
    result = one("COPY INTO t FROM 's3://b/' CREDENTIALS = (AWS_KEY_ID = 'abcd' junk) FORCE = TRUE")  # pragma: allowlist secret (fake key)
    assert result.text == "COPY INTO t FROM 's3://b/' CREDENTIALS = (AWS_KEY_ID '[removed]'"


def test_the_longer_secret_is_removed_first():
    result = one("CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = 'abcd' "  # pragma: allowlist secret (fake key)
                 "AWS_SECRET_KEY = 'abcdefghij') COMMENT = 'abcdefghij'")  # pragma: allowlist secret (fake key)
    assert result.properties["COMMENT"] == "[removed]"
    assert "efghij" not in result.text


def test_a_stage_name_takes_at_most_three_parts():
    result = one("COPY INTO t FROM @a.b.c.d")
    assert errors(result) == [("FROM isn't a stage reference Snowflake reads. Write @ and the stage's name, then a "
                              "path starting with a slash if you need one.")]


def test_a_second_partition_by_ends_the_first_and_is_an_error():
    result = one("COPY INTO @s/ FROM t PARTITION BY a PARTITION BY b")
    assert errors(result) == ["PARTITION BY is given twice. Keep one."]
    # A comment between the two words makes them two tokens, which the expression's reader stops at too.
    split = one("COPY INTO @s/ FROM t PARTITION BY a PARTITION /* c */ BY b")
    assert errors(split) == ["PARTITION BY is given twice. Keep one."]


def test_a_statement_too_nested_to_read_keeps_the_s3_compatible_caution(monkeypatch):
    def deep(text):
        raise RecursionError

    monkeypatch.setattr(slv, "_statement", deep)
    compat = one("COPY INTO t FROM 's3compat://b/' CREDENTIALS = (AWS_KEY_ID = 'abcdefgh')")  # pragma: allowlist secret (fake key)
    assert errors(compat) == [slv._TOO_NESTED]
    assert any("no storage integration for S3-compatible storage" in m for m in warnings(compat))
    s3 = one("COPY INTO t FROM 's3://b/' CREDENTIALS = (AWS_KEY_ID = 'abcdefgh')")  # pragma: allowlist secret (fake key)
    assert any(m.startswith("This statement holds AWS_KEY_ID in plain text, where") for m in errors(s3))
    assert warnings(s3) == []


def test_s3_keys_without_a_token_get_no_token_error():
    result = one("CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = 'abcdefgh')")  # pragma: allowlist secret (fake key)
    assert not any(m.startswith("AWS_TOKEN is the third part") for m in errors(result))


def test_an_s3_master_key_with_no_type_is_client_side_encryption():
    result = one("CREATE STAGE s URL = 's3://b/' ENCRYPTION = (MASTER_KEY = 'abcdefgh')")  # pragma: allowlist secret (fake key)
    assert result.properties["encryption_type"] == "AWS_CSE"
    assert errors(result) == []


def test_a_copy_group_given_twice_is_an_error():
    meta = one("COPY INTO t FROM @s INCLUDE_METADATA = (a = METADATA$FILENAME) INCLUDE_METADATA = (b = METADATA$FILENAME)")
    assert errors(meta) == ["INCLUDE_METADATA is given twice. Keep one."]
    fmt = one("COPY INTO t FROM @s FILE_FORMAT = (TYPE = CSV) FILE_FORMAT = (TYPE = CSV)")
    assert errors(fmt) == ["FILE_FORMAT is given twice. Keep one."]


def test_a_qualified_stage_name_finds_a_stage_created_by_its_last_part():
    _stage, copy = validate("CREATE STAGE st; COPY INTO t FROM @db.sch.st")
    assert copy.properties["stage_resolved"] == "in these statements"


def test_a_copy_takes_the_type_of_the_file_format_its_stage_names():
    *_, copy = validate("CREATE FILE FORMAT ff TYPE = XML; CREATE STAGE st FILE_FORMAT = (FORMAT_NAME = 'ff'); "
                        "COPY INTO t FROM @st")
    assert copy.properties["file_format_type"] == "XML"


def test_a_sas_token_is_cut_from_the_address_once():
    result = one("CREATE STAGE s URL = 'azure://a.blob.core.windows.net/c/?sv=abcdef' STORAGE_INTEGRATION = i")
    assert result.text == "CREATE STAGE s URL = 'azure://a.blob.core.windows.net/c/?[removed]' STORAGE_INTEGRATION = i"


def test_a_transform_reads_a_stage_in_quotes():
    result = one("COPY INTO t FROM (SELECT $1 FROM '@s/p')")
    assert result.properties["stage"] == "@s/p"
    assert errors(result) == []


def test_text_after_a_secret_name_with_no_single_value_is_removed_from_properties():
    result = one("COPY INTO @s/ FROM t PARTITION BY AWS_TOKEN || x")
    assert result.properties["PARTITION BY"] == "AWS_TOKEN[removed]"


def test_a_stage_created_twice_gets_one_warning_and_once_gets_none():
    first, second = validate("CREATE STAGE s; CREATE STAGE s")
    assert first.findings == []
    assert warnings(second) == [("Stage s is created more than once in these statements, and the later one replaces "
                                "the earlier. Keep one definition.")]


def test_quoted_secret_names_past_the_cap_are_still_named():
    sql = ("CREATE STAGE s URL = 's3://b/' CREDENTIALS = ("
           + " ".join(f"\"AWS_KEY_ID\" = 'k{i:06d}'" for i in range(51)) + ")")
    result = one(sql)
    assert any("holds AWS_KEY_ID in plain text" in m for m in errors(result))


def test_a_hidden_rest_after_two_spaces_keeps_one_space():
    result = one("COPY INTO t FROM 's3://b/' CREDENTIALS = (AWS_KEY_ID  abcd junk)")
    assert result.text == "COPY INTO t FROM 's3://b/' CREDENTIALS = (AWS_KEY_ID '[removed]'"


def test_a_copy_before_its_stage_still_takes_the_stage_formats_type():
    fmt, copy, stage = validate("CREATE FILE FORMAT ff TYPE = XML; COPY INTO t FROM @st; "
                                "CREATE STAGE st FILE_FORMAT = (FORMAT_NAME = 'ff')")
    assert copy.properties["file_format_type"] == "XML"
    assert stage.properties["file_format_resolved"] == "in these statements"


def test_a_stage_whose_file_format_is_not_in_the_set_gives_its_copy_no_type():
    _copy, _stage = validate("COPY INTO t FROM @st; CREATE STAGE st FILE_FORMAT = (FORMAT_NAME = 'elsewhere')")
    assert "file_format_type" not in _copy.properties


def test_partition_by_without_parentheses_keeps_every_token():
    assert one("COPY INTO @s/ FROM t PARTITION BY a || b").properties["PARTITION BY"] == "a || b"


def test_a_secret_name_at_the_very_end_is_read_without_a_crash():
    result = one("COPY INTO t FROM 's3://b/' CREDENTIALS = (AWS_KEY_ID =")
    assert "AWS_KEY_ID has no value after the equals sign. Give it one." in errors(result)


def test_limits_take_their_edge_values():
    twenty = "x" * 20
    fmt = one(f"CREATE FILE FORMAT f TYPE = CSV FIELD_DELIMITER = '{twenty}'")
    assert errors(fmt) == []
    over = one(f"CREATE FILE FORMAT f TYPE = CSV FIELD_DELIMITER = '{twenty}x'")
    assert errors(over) == ["FIELD_DELIMITER is longer than 20 characters, which Snowflake doesn't allow. Shorten it."]
    for n in (1, 99):
        put = one(f"PUT file:///tmp/a @s PARALLEL = {n}")
        assert not any(m.startswith("PARALLEL is") for m in errors(put)), n
    skip = one("COPY INTO t FROM @s ON_ERROR = SKIP_FILE_1")
    assert errors(skip) == [] and skip.properties["on_error"] == {"mode": "SKIP_FILE", "rows": 1}
    files = ", ".join(f"'f{i}'" for i in range(slv.MAX_FILES))
    assert not any(m.startswith("FILES lists") for m in errors(one(f"COPY INTO t FROM @s FILES = ({files})")))


def test_s3_temporary_keys_with_all_three_parts_get_no_pair_or_token_error():
    result = one("CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = 'abcdefgh' "  # pragma: allowlist secret (fake key)
                 "AWS_SECRET_KEY = 'ijklmnop' AWS_TOKEN = 'qrstuvwx')")  # pragma: allowlist secret (fake key)
    assert not any(m.startswith(("AWS_TOKEN is the third part", "AWS_KEY_ID and AWS_SECRET_KEY go together"))
                   for m in errors(result))


def test_a_secret_value_before_a_last_option_name_and_equals_hides_only_the_value():
    result = one("COPY INTO t FROM 's3://b/' CREDENTIALS = (AWS_KEY_ID = 'abcd' FORCE =")  # pragma: allowlist secret (fake key)
    assert result.text == "COPY INTO t FROM 's3://b/' CREDENTIALS = (AWS_KEY_ID = '[removed]' FORCE ="
