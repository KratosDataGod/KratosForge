"""Snowflake stages, file formats and COPY INTO checked on this PC (SF-009, snowflake_loading_validate.py).

Good statements of each kind pass, each documented rule has an error or a warning that names it, stages
and file formats resolve across statements, PUT and GET are named as client commands the SQL API doesn't
run, inline credentials are flagged and never come back, and every message is a plain sentence with a
next step. The rules come from Snowflake's CREATE STAGE, CREATE FILE FORMAT, COPY INTO <table>,
COPY INTO <location>, PUT, GET and SQL API references."""

from __future__ import annotations

import json

import pytest

from fabric_desktop import snowflake_loading_validate as slv
from fabric_desktop.snowflake_loading_validate import ERROR, LABEL, REMOVED, WARNING, validate
from fabric_desktop.snowflake_objects_validate import LABEL as OBJECTS_LABEL
from tests.cpu_time import gc_paused


def one(sql: str) -> slv.Result:
    results = validate(sql)
    assert len(results) == 1, [r.text for r in results]
    return results[0]


def errors(result: slv.Result) -> list[str]:
    return [f.message for f in result.findings if f.severity == ERROR]


def warnings(result: slv.Result) -> list[str]:
    return [f.message for f in result.findings if f.severity == WARNING]


# ---------------------------------------------------------------------------- good statements

GOOD = [
    ("CREATE STAGE my_stage", "stage", "my_stage"),
    (("CREATE OR REPLACE STAGE db.sch.st ENCRYPTION = (TYPE = 'SNOWFLAKE_FULL') DIRECTORY = (ENABLE = TRUE "
     "AUTO_REFRESH = FALSE) COMMENT = 'landing'"), "stage", "db.sch.st"),
    (("CREATE STAGE st ENCRYPTION = (TYPE = 'SNOWFLAKE_SSE') FILE_FORMAT = (TYPE = JSON STRIP_OUTER_ARRAY = TRUE) "
     "STAGE_UNDROP_RETENTION_TIME_IN_DAYS = 7"), "stage", "st"),
    (("CREATE STAGE s3st URL = 's3://bucket/load/' STORAGE_INTEGRATION = s3_int "
     "ENCRYPTION = (TYPE = 'AWS_SSE_KMS' KMS_KEY_ID = 'aws/key') USE_PRIVATELINK_ENDPOINT = TRUE"), "stage", "s3st"),
    (("CREATE STAGE govst URL = 's3gov://bucket/' STORAGE_INTEGRATION = gov_int DIRECTORY = (ENABLE = TRUE "
     "REFRESH_ON_CREATE = TRUE AUTO_REFRESH = TRUE AWS_SNS_TOPIC = 'arn')"), "stage", "govst"),
    (("CREATE STAGE gst URL = 'gcs://bucket/path/' STORAGE_INTEGRATION = gcs_int "
     "ENCRYPTION = (TYPE = 'GCS_SSE_KMS') DIRECTORY = (ENABLE = TRUE NOTIFICATION_INTEGRATION = 'ni')"), "stage", "gst"),
    (("CREATE STAGE IF NOT EXISTS azst URL = 'azure://acct.blob.core.windows.net/container/path/' "
     "STORAGE_INTEGRATION = az_int ENCRYPTION = (TYPE = 'NONE')"), "stage", "azst"),
    ("CREATE STAGE pub URL = 's3://public-bucket/'", "stage", "pub"),
    ("CREATE STAGE role_free URL = 's3://b/p/' STORAGE_INTEGRATION = i WITH TAG (cost = 'etl')", "stage", "role_free"),
    ("CREATE FILE FORMAT f", "file_format", "f"),
    (("CREATE OR REPLACE FILE FORMAT db.sch.csv_fmt TYPE = CSV FIELD_DELIMITER = '|' RECORD_DELIMITER = '\\n' "
     "SKIP_HEADER = 1 NULL_IF = ('NULL', '') FIELD_OPTIONALLY_ENCLOSED_BY = '\"' EMPTY_FIELD_AS_NULL = TRUE "
     "COMPRESSION = GZIP ENCODING = 'UTF8' DATE_FORMAT = AUTO COMMENT = 'csv'"), "file_format", "db.sch.csv_fmt"),
    ("CREATE FILE FORMAT j TYPE = 'JSON' STRIP_OUTER_ARRAY = TRUE ALLOW_DUPLICATE = FALSE", "file_format", "j"),
    ("CREATE TEMPORARY FILE FORMAT a TYPE = AVRO COMPRESSION = ZSTD", "file_format", "a"),
    ("CREATE VOLATILE FILE FORMAT o TYPE = ORC TRIM_SPACE = TRUE", "file_format", "o"),
    ("CREATE FILE FORMAT p TYPE = PARQUET BINARY_AS_TEXT = FALSE USE_VECTORIZED_SCANNER = TRUE", "file_format", "p"),
    ("CREATE FILE FORMAT x TYPE = XML STRIP_OUTER_ELEMENT = TRUE PRESERVE_SPACE = FALSE", "file_format", "x"),
    ("CREATE FILE FORMAT h TYPE = CSV PARSE_HEADER = TRUE ERROR_ON_COLUMN_COUNT_MISMATCH = FALSE", "file_format", "h"),
    ("COPY INTO t FROM @%t", "copy_into_table", "t"),
    ("COPY INTO t FROM @~/staged/ FILE_FORMAT = (TYPE = CSV SKIP_HEADER = 1)", "copy_into_table", "t"),
    (("COPY INTO db.sch.t FROM '@\"My Stage\"/2024/' ON_ERROR = CONTINUE PURGE = TRUE RETURN_FAILED_ONLY = TRUE "
     "SIZE_LIMIT = 1000000 TRUNCATECOLUMNS = TRUE"), "copy_into_table", "db.sch.t"),
    (("COPY INTO t FROM 's3://bucket/data/' STORAGE_INTEGRATION = s3_int FILE_FORMAT = (TYPE = PARQUET) "
     "MATCH_BY_COLUMN_NAME = CASE_INSENSITIVE"), "copy_into_table", "t"),
    ("COPY INTO t (a, b) FROM (SELECT $1, t.$2 FROM @~/f.csv t) FILE_FORMAT = (TYPE = CSV)", "copy_into_table", "t"),
    ("COPY INTO t FROM @~ FILES = ('a.csv', 'b.csv') VALIDATION_MODE = RETURN_10_ROWS", "copy_into_table", "t"),
    ("COPY INTO t FROM @~ VALIDATION_MODE = RETURN_ALL_ERRORS ENFORCE_LENGTH = TRUE", "copy_into_table", "t"),
    ("COPY INTO @~/unload/ FROM t", "copy_into_location", "@~/unload/"),
    (("COPY INTO @%t/out/data_ FROM (SELECT a, b FROM t WHERE a > 1) FILE_FORMAT = (TYPE = CSV COMPRESSION = NONE "
     "FILE_EXTENSION = 'csv') HEADER = TRUE OVERWRITE = TRUE MAX_FILE_SIZE = 5368709120 DETAILED_OUTPUT = TRUE"),
     "copy_into_location", "@%t/out/data_"),
    (("COPY INTO 's3://bucket/unload/run_' FROM t STORAGE_INTEGRATION = s3_int FILE_FORMAT = (TYPE = PARQUET) "
     "PARTITION BY ('date=' || TO_VARCHAR(d)) INCLUDE_QUERY_ID = TRUE"), "copy_into_location", "external location"),
    ("COPY INTO @~/one.csv.gz FROM t SINGLE = TRUE VALIDATION_MODE = RETURN_ROWS", "copy_into_location", "@~/one.csv.gz"),
]


@pytest.mark.parametrize("sql, kind, name", GOOD, ids=[f"{k}-{i}" for i, (_, k, _n) in enumerate(GOOD)])
def test_good_statements_pass_with_no_errors(sql, kind, name):
    result = one(sql)
    assert result.kind == kind and result.name == name
    assert result.ok and not errors(result), errors(result)
    assert result.label == LABEL


def test_every_result_has_the_same_label_as_the_sf008_check():
    assert LABEL == OBJECTS_LABEL and "not Snowflake's own" in LABEL and "nothing was sent" in LABEL
    for result in validate("CREATE STAGE s; SELECT 1; PUT file:///x @s; COPY INTO"):
        assert result.label == LABEL and result.to_dict()["label"] == LABEL


def test_the_properties_come_back_parsed():
    stage, fmt, load, unload = validate(
        "CREATE STAGE db.s.raw URL = 's3://b/raw/' STORAGE_INTEGRATION = i FILE_FORMAT = (FORMAT_NAME = 'csv_fmt');"
        "CREATE FILE FORMAT csv_fmt TYPE = CSV SKIP_HEADER = 1;"
        "COPY INTO t FROM @raw/2024/ PATTERN = '.*[.]csv' ON_ERROR = 'SKIP_FILE_5%';"
        "COPY INTO @raw/out/ FROM (SELECT 1) PARTITION BY ('a')")
    assert stage.properties["stage_type"] == "external" and stage.properties["cloud"] == "s3"
    assert stage.properties["URL"] == "s3://b/raw/" and stage.properties["STORAGE_INTEGRATION"] == "i"
    assert stage.properties["format_name_key"] == "CSV_FMT" and stage.properties["name_key"] == "DB.S.RAW"
    assert fmt.properties["TYPE"] == "CSV" and fmt.properties["options"] == {"SKIP_HEADER": "1"}
    assert load.properties["stage"] == "@raw/2024/" and load.properties["stage_kind"] == "named"
    assert load.properties["on_error"] == {"mode": "SKIP_FILE", "percent": 5.0}
    assert load.properties["file_format_type"] == "CSV"
    assert unload.properties["query"] == "SELECT 1" and unload.properties["PARTITION BY"] == "'a'"
    internal = one("CREATE STAGE s")
    assert internal.properties["stage_type"] == "internal" and "URL" not in internal.properties
    d = internal.to_dict()
    assert d["kind"] == "stage" and d["ok"] is True and d["findings"] == []
    assert one("CREATE FILE FORMAT f").properties["TYPE"] == "CSV"
    rows = one("COPY INTO t FROM @s ON_ERROR = SKIP_FILE_10").properties["on_error"]
    assert rows == {"mode": "SKIP_FILE", "rows": 10}
    assert one("COPY INTO t FROM @s FILES = ('a', 'b')").properties["FILES"] == ["a", "b"]


# ---------------------------------------------------------------------------- errors

ERRORS = [
    # stages
    ("CREATE OR REPLACE STAGE IF NOT EXISTS s", "OR REPLACE and IF NOT EXISTS"),
    ("CREATE VOLATILE STAGE s", "VOLATILE applies to file formats"),
    ("CREATE STAGE s URL = s3://b/", "URL takes a storage address in single quotes"),
    ("CREATE STAGE s URL = 'ftp://b/p/'", "uses ftp, and Snowflake reads s3"),
    ("CREATE STAGE s URL = 'bucket/p/'", "isn't a storage address Snowflake reads"),
    ("CREATE STAGE s URL = 's3:///p/'", "has no bucket or account"),
    ("CREATE STAGE s URL = 'azure://acct.blob.core.windows.net/'", "names an Azure account but no container"),
    ("CREATE STAGE s URL = 's3://b/' URL = 's3://c/'", "URL is given twice"),
    ("CREATE STAGE s STORAGE_INTEGRATION = i", "STORAGE_INTEGRATION is for an external stage"),
    ("CREATE STAGE s URL = 's3://b/' STAGE_UNDROP_RETENTION_TIME_IN_DAYS = 1", "is for an internal stage"),
    ("CREATE STAGE s URL = 's3://b/' STORAGE_INTEGRATION = 'i'", "STORAGE_INTEGRATION takes an integration's name"),
    ("CREATE STAGE s URL = 's3://b/' STORAGE_INTEGRATION = i CREDENTIALS = (AWS_ROLE = 'arn')",
     "STORAGE_INTEGRATION and CREDENTIALS are alternatives"),
    ("CREATE STAGE s URL = 'gcs://b/' CREDENTIALS = (AWS_ROLE = 'arn')", "Google Cloud Storage takes no CREDENTIALS"),
    ("CREATE STAGE s URL = 'azure://a.blob.core.windows.net/c/' CREDENTIALS = (AWS_ROLE = 'arn')",
     "AWS_ROLE isn't a credential for Microsoft Azure storage. Use AZURE_SAS_TOKEN there"),
    ("CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_ROLE = arn)", "AWS_ROLE takes a value in single quotes"),
    ("CREATE STAGE s URL = 's3://b/' CREDENTIALS = ()", "CREDENTIALS is empty"),
    ("CREATE STAGE s URL = 's3compat://b/p/' CREDENTIALS = (AWS_KEY_ID = 'k' AWS_SECRET_KEY = 's')",  # pragma: allowlist secret
     "needs ENDPOINT"),
    ("CREATE STAGE s URL = 's3://b/' ENDPOINT = 'x.example.com'", "ENDPOINT is for an S3-compatible stage"),
    ("CREATE STAGE s URL = 'gcs://b/' AWS_ACCESS_POINT_ARN = 'arn'", "AWS_ACCESS_POINT_ARN is for an Amazon S3 stage"),
    ("CREATE STAGE s URL = 's3://b/' USE_PRIVATELINK_ENDPOINT = 'yes'", "USE_PRIVATELINK_ENDPOINT takes TRUE or FALSE"),
    ("CREATE STAGE s ENCRYPTION = (TYPE = 'AWS_SSE_S3')", "ENCRYPTION TYPE AWS_SSE_S3 isn't one for an internal stage"),
    ("CREATE STAGE s URL = 'gcs://b/' ENCRYPTION = (TYPE = 'AWS_SSE_S3')",
     "isn't one for Google Cloud Storage storage. Use GCS_SSE_KMS or NONE"),
    ("CREATE STAGE s URL = 'azure://a.blob.core.windows.net/c/' ENCRYPTION = (TYPE = 'AZURE_CSE')",
     "ENCRYPTION TYPE AZURE_CSE needs a MASTER_KEY"),
    ("CREATE STAGE s URL = 's3://b/' ENCRYPTION = (TYPE = 'AWS_SSE_S3' KMS_KEY_ID = 'k')",
     "KMS_KEY_ID goes only with AWS_SSE_KMS or GCS_SSE_KMS"),
    ("CREATE STAGE s ENCRYPTION = (KMS_KEY_ID = 'k')", "ENCRYPTION needs a TYPE"),
    ("CREATE STAGE s ENCRYPTION = (TYPE = 'SNOWFLAKE_SSE' ALGO = 'x')", "ALGO isn't an ENCRYPTION option"),
    ("CREATE STAGE s URL = 's3compat://b/p/' ENDPOINT = 'e' ENCRYPTION = (TYPE = 'NONE')",
     "ENCRYPTION isn't documented for S3-compatible storage"),
    ("CREATE STAGE s DIRECTORY = (AUTO_REFRESH = TRUE)", "DIRECTORY needs ENABLE"),
    ("CREATE STAGE s DIRECTORY = (ENABLE = TRUE REFRESH_ON_CREATE = TRUE)",
     "DIRECTORY's REFRESH_ON_CREATE isn't documented for an internal stage"),
    ("CREATE STAGE s URL = 's3://b/' DIRECTORY = (ENABLE = TRUE NOTIFICATION_INTEGRATION = 'n')",
     "NOTIFICATION_INTEGRATION isn't documented for Amazon S3 storage"),
    ("CREATE STAGE s DIRECTORY = (ENABLE = 'yes')", "DIRECTORY's ENABLE takes TRUE or FALSE"),
    ("CREATE STAGE s FILE_FORMAT = (FORMAT_NAME = 'f' TYPE = CSV)", "either FORMAT_NAME or TYPE"),
    ("CREATE STAGE s FILE_FORMAT = (TYPE = TSV)", "TYPE TSV isn't a file format type"),
    ("CREATE STAGE s FILE_FORMAT = TYPE", "FILE_FORMAT takes its options in parentheses"),
    ("CREATE STAGE s FILE_FORMAT = (TYPE = CSV", "opens a parenthesis that isn't closed"),
    ("CREATE STAGE s FILE_FORMAT = (TYPE CSV)", "which isn't an option written as NAME = value"),
    ("CREATE STAGE s ENCRYPTION = (TYPE = 'SNOWFLAKE_SSE') ENCRYPTION = (TYPE = 'SNOWFLAKE_SSE')", "ENCRYPTION is given twice"),
    ("CREATE STAGE s REGION = 'x'", "REGION isn't a CREATE STAGE parameter"),
    ("CREATE STAGE s EXTERNAL", "EXTERNAL isn't a clause CREATE STAGE takes"),
    ("CREATE STAGE s COMMENT = 5", "COMMENT takes a string"),
    ("CREATE STAGE s STAGE_UNDROP_RETENTION_TIME_IN_DAYS = -1", "of 0 or more"),
    ("CREATE STAGE 9s", "isn't a valid Snowflake identifier"),
    # file formats: types and options
    ("CREATE FILE FORMAT f TYPE = TSV", "TYPE TSV isn't a file format type. Use CSV, JSON, AVRO, ORC, PARQUET or XML"),
    ("CREATE FILE FORMAT f TYPE = CUSTOM", "TYPE CUSTOM isn't a file format type"),
    ("CREATE FILE FORMAT f TYPE = JSON SKIP_HEADER = 1", "SKIP_HEADER is a file format option for CSV files, not for JSON"),
    ("CREATE FILE FORMAT f TYPE = PARQUET STRIP_OUTER_ARRAY = TRUE",
     "STRIP_OUTER_ARRAY is a file format option for JSON files, not for PARQUET"),
    ("CREATE FILE FORMAT f TYPE = CSV STRIP_OUTER_ELEMENT = TRUE", "for XML files, not for CSV"),
    ("CREATE FILE FORMAT f TYPE = ORC COMPRESSION = GZIP",
     "COMPRESSION is a file format option for CSV, JSON, AVRO, PARQUET and XML files, not for ORC"),
    ("CREATE FILE FORMAT f TYPE = XML NULL_IF = ('x')", "NULL_IF is a file format option for"),
    ("CREATE FILE FORMAT f TYPE = CSV SKIP_HEDER = 1", "SKIP_HEDER isn't a file format option Snowflake documents"),
    ("CREATE FILE FORMAT f TYPE = AVRO COMPRESSION = BZ2", "COMPRESSION is BZ2, and Snowflake takes"),
    ("CREATE FILE FORMAT f TYPE = PARQUET COMPRESSION = GZIP", "COMPRESSION is GZIP, and Snowflake takes AUTO, LZO, SNAPPY or NONE"),
    ("CREATE FILE FORMAT f TYPE = CSV BINARY_FORMAT = BASE32", "BINARY_FORMAT is BASE32"),
    ("CREATE FILE FORMAT f TYPE = CSV ENCODING = 'EBCDIC'", "ENCODING is EBCDIC"),
    ("CREATE FILE FORMAT f TYPE = CSV SKIP_HEADER = 'one'", "SKIP_HEADER takes a whole number"),
    ("CREATE FILE FORMAT f TYPE = CSV SKIP_HEADER = -1", "of 0 or more"),
    ("CREATE FILE FORMAT f TYPE = CSV TRIM_SPACE = 'TRUE'", "TRIM_SPACE takes TRUE or FALSE"),
    ("CREATE FILE FORMAT f TYPE = CSV NULL_IF = NULL", "NULL_IF takes strings in single quotes"),
    ("CREATE FILE FORMAT f TYPE = CSV FIELD_DELIMITER = TAB", "FIELD_DELIMITER takes a string in single quotes or NONE"),
    ("CREATE FILE FORMAT f TYPE = CSV DATE_FORMAT = ISO", "DATE_FORMAT takes a string in single quotes or AUTO"),
    ("CREATE FILE FORMAT f TYPE = CSV SKIP_HEADER = 1 PARSE_HEADER = TRUE", "SKIP_HEADER isn't supported with PARSE_HEADER"),
    ("CREATE FILE FORMAT f TYPE = CSV FIELD_DELIMITER = '||' RECORD_DELIMITER = '|'", "can't be one a part of the other"),
    ("CREATE FILE FORMAT f TYPE = CSV FIELD_DELIMITER = '" + "x" * 21 + "'", "longer than 20 characters"),
    ("CREATE FILE FORMAT f TYPE = CSV FIELD_OPTIONALLY_ENCLOSED_BY = '`'", "FIELD_OPTIONALLY_ENCLOSED_BY takes"),
    ("CREATE FILE FORMAT f FORMAT_NAME = 'g'", "FORMAT_NAME names an existing file format"),
    ("CREATE FILE FORMAT f TYPE = CSV TYPE = JSON", "TYPE is given twice"),
    ("CREATE FILE FORMAT f TYPE = CSV COMMENT = x", "COMMENT takes a string"),
    ("CREATE FILE FORMAT f TYPE CSV", "TYPE isn't a clause CREATE FILE FORMAT takes"),
    ("CREATE OR REPLACE FILE FORMAT IF NOT EXISTS f", "OR REPLACE and IF NOT EXISTS"),
    # COPY INTO <table>
    ("COPY INTO t @s", "COPY INTO needs FROM"),
    ("COPY INTO t FROM", "FROM has no source"),
    ("COPY INTO t FROM s", "loads from a stage written with @"),
    ("COPY INTO t FROM @s+x", "isn't a stage reference Snowflake reads"),
    ("COPY INTO t FROM @1s", "stage name that isn't a valid Snowflake identifier"),
    ("COPY INTO t FROM @s PATTERN = '.*[.csv'", "PATTERN isn't a regular expression that compiles at position 2"),
    ("COPY INTO t FROM @s PATTERN = '(a'", "PATTERN isn't a regular expression that compiles"),
    ("COPY INTO t FROM @s PATTERN = csv", "PATTERN takes a regular expression in single quotes"),
    ("COPY INTO t FROM @s ON_ERROR = SKIP_FILE_10%", "ON_ERROR with a percentage needs single quotes"),
    ("COPY INTO t FROM @s ON_ERROR = SKIP_ALL", "ON_ERROR is SKIP_ALL, and Snowflake takes CONTINUE"),
    ("COPY INTO t FROM @s ON_ERROR = 'SKIP_FILE_x'", "ON_ERROR is SKIP_FILE_x"),
    ("COPY INTO t FROM @s ON_ERROR = SKIP_FILE_0", "ON_ERROR SKIP_FILE_0 skips at 0 error rows"),
    ("COPY INTO t FROM @s ON_ERROR = 'SKIP_FILE_101%'", "percentage is outside 0 to 100"),
    ("COPY INTO t FROM @s ON_ERROR = 'SKIP_FILE_0%'", "percentage is outside 0 to 100"),
    ("COPY INTO t FROM @s SIZE_LIMIT = 0", "SIZE_LIMIT is 0, and Snowflake accepts values of 1 or more"),
    ("COPY INTO t FROM @s PURGE = 'TRUE'", "PURGE takes TRUE or FALSE"),
    ("COPY INTO t FROM @s FORCE = 1", "FORCE takes TRUE or FALSE"),
    ("COPY INTO t FROM @s MATCH_BY_COLUMN_NAME = YES", "MATCH_BY_COLUMN_NAME is YES"),
    ("COPY INTO t FROM @s LOAD_MODE = FAST", "LOAD_MODE is FAST"),
    ("COPY INTO t FROM @s VALIDATION_MODE = RETURN_ROWS", "a load takes RETURN_n_ROWS"),
    (("COPY INTO t FROM @s FILE_FORMAT = (TYPE = JSON) MATCH_BY_COLUMN_NAME = CASE_SENSITIVE "
     "VALIDATION_MODE = RETURN_ERRORS"), "MATCH_BY_COLUMN_NAME can't be used with VALIDATION_MODE"),
    ("COPY INTO t FROM (SELECT $1 FROM @s) MATCH_BY_COLUMN_NAME = CASE_SENSITIVE",
     "MATCH_BY_COLUMN_NAME can't be used with a SELECT transform"),
    ("COPY INTO t FROM (SELECT $1 FROM @s) INFER_NESTED_TYPES = FALSE", "INFER_NESTED_TYPES can't be used with a SELECT"),
    ("COPY INTO t FROM (SELECT $1 FROM @s) VALIDATION_MODE = RETURN_ERRORS", "VALIDATION_MODE doesn't work with a COPY"),
    ("COPY INTO t FROM (SELECT $1 FROM @s) LOAD_MODE = ADD_FILES_COPY", "ADD_FILES_COPY works only without a transform"),
    ("COPY INTO t FROM (SELECT DISTINCT $1 FROM @s)", "doesn't support DISTINCT"),
    ("COPY INTO t FROM (SELECT $1 FROM @%t)", "not from a table stage"),
    ("COPY INTO t FROM (SELECT $1 FROM 's3://b/p/')", "not from a storage address"),
    ("COPY INTO t FROM (SELECT 1)", "doesn't read from a stage"),
    ("COPY INTO t FROM (SELEC $1 FRM @s)", "isn't Snowflake SQL this check can read"),
    ("COPY INTO t FROM @s INCLUDE_METADATA = (f = METADATA$FILENAME)", "INCLUDE_METADATA works only with MATCH_BY_COLUMN_NAME"),
    ("COPY INTO t FROM @s ENFORCE_LENGTH = TRUE TRUNCATECOLUMNS = TRUE", "say opposite things"),
    ("COPY INTO t FROM @s ENFORCE_LENGTH = FALSE TRUNCATECOLUMNS = FALSE", "say opposite things"),
    ("COPY INTO t FROM @s FILES = ()", "FILES is empty"),
    ("COPY INTO t FROM @s FILES = (" + ", ".join(f"'f{i}'" for i in range(1001)) + ")",
     "FILES lists 1,001 files, and Snowflake takes at most 1,000"),
    ("COPY INTO t FROM @s FILES = (a.csv)", "FILES takes names in single quotes"),
    ("COPY INTO t FROM @s FILES = ('a') FILES = ('b')", "FILES is given twice"),
    ("COPY INTO t FROM @s SINGLE = TRUE", "SINGLE is an option for unloading to a location, and this loads"),
    ("COPY INTO t FROM @s PARTITION BY ('x')", "PARTITION BY is for unloading"),
    ("COPY INTO t FROM @s SKIP_HEADER = 1", "SKIP_HEADER is a file format option. Put it inside FILE_FORMAT"),
    ("COPY INTO t FROM @s RETRY = 3", "RETRY isn't a COPY INTO option Snowflake documents"),
    ("COPY INTO t FROM @s STORAGE_INTEGRATION = i", "STORAGE_INTEGRATION goes with an external location"),
    ("COPY INTO t FROM @s CREDENTIALS = (AWS_ROLE = 'r')", "CREDENTIALS goes with an external location"),
    ("COPY INTO t FROM 'gcs://b/p/' CREDENTIALS = (AWS_ROLE = 'r')", "Google Cloud Storage takes no CREDENTIALS"),
    ("COPY INTO t FROM 'nfs://b/p/'", "uses nfs"),
    ("COPY INTO t FROM @s FILE_FORMAT = (TYPE = XML) MATCH_BY_COLUMN_NAME = CASE_SENSITIVE",
     "MATCH_BY_COLUMN_NAME works with CSV, JSON, AVRO, ORC and PARQUET files, and this file format is XML"),
    ("COPY INTO t FROM @s FILE_FORMAT = (TYPE = CSV) LOAD_MODE = ADD_FILES_COPY", "copies raw Parquet files only"),
    ("COPY INTO t FROM @s FILE_FORMAT = (TYPE = JSON SKIP_HEADER = 1)", "SKIP_HEADER is a file format option for CSV"),
    ("COPY INTO t FROM @s FOO", "FOO isn't a clause COPY INTO takes"),
    ("COPY INTO 1t FROM @s", "isn't a valid Snowflake identifier"),
    # COPY INTO <location>
    ("COPY INTO @s/out/ FROM t FILE_FORMAT = (TYPE = AVRO)", "unloads CSV, JSON or PARQUET files, and this file format is AVRO"),
    ("COPY INTO @s/out/ FROM t FILE_FORMAT = (TYPE = XML)", "this file format is XML"),
    ("COPY INTO @s/out/ FROM t PARTITION BY ('a') OVERWRITE = TRUE", "PARTITION BY can't be used with OVERWRITE = TRUE"),
    ("COPY INTO @s/out/ FROM t PARTITION BY ('a') SINGLE = TRUE", "PARTITION BY can't be used with SINGLE = TRUE"),
    ("COPY INTO @s/out/ FROM t PARTITION BY ('a') INCLUDE_QUERY_ID = FALSE",
     "PARTITION BY can't be used with INCLUDE_QUERY_ID = FALSE"),
    ("COPY INTO @s/out/ FROM t INCLUDE_QUERY_ID = TRUE SINGLE = TRUE", "INCLUDE_QUERY_ID = TRUE can't be used with SINGLE"),
    ("COPY INTO @s/out/ FROM t INCLUDE_QUERY_ID = TRUE OVERWRITE = TRUE", "can't be used with OVERWRITE = TRUE"),
    ("COPY INTO @s/out/ FROM t MAX_FILE_SIZE = 5368709121", "from 1 to 5,368,709,120"),
    ("COPY INTO @s/out/ FROM t VALIDATION_MODE = RETURN_ERRORS", "an unload takes only RETURN_ROWS"),
    ("COPY INTO @s/out/ FROM t ON_ERROR = CONTINUE", "ON_ERROR is an option for loading into a table, and this unloads"),
    ("COPY INTO @s/out/ FROM t PURGE = TRUE", "PURGE is an option for loading into a table"),
    ("COPY INTO @s/out/ FROM t FILES = ('a')", "FILES is an option for loading into a table"),
    ("COPY INTO @s/out/ FROM t PATTERN = '.*'", "PATTERN is an option for loading into a table"),
    ("COPY INTO @s/out/ FROM (SELEC 1)", "The query in FROM isn't a query"),
    ("COPY INTO @s/out/ FROM t PARTITION BY", "PARTITION BY has no expression"),
    ("COPY INTO @s/out/ FROM t PARTITION BY a PARTITION BY b", "PARTITION BY is given twice"),
    ("COPY INTO @s/out/ FROM t HEADER = 'yes'", "HEADER takes TRUE or FALSE"),
    ("COPY INTO 's3://b/out/' FROM t STORAGE_INTEGRATION = i CREDENTIALS = (AWS_ROLE = 'r')",
     "STORAGE_INTEGRATION and CREDENTIALS are alternatives"),
    ("COPY INTO 's3://b/out/' FROM t ENCRYPTION = (TYPE = 'SNOWFLAKE_SSE')", "isn't one for Amazon S3 storage"),
    # PUT and GET
    ("PUT file:///tmp/a.csv @s", "PUT is a client command"),
    ("GET @s/out/ file:///tmp/", "GET is a client command"),
    ("PUT /tmp/a.csv @s", "PUT needs a local path that starts with file and two slashes"),
    ("PUT 'C:/data/a.csv' @s", "PUT's local path needs to start with file"),
    ("PUT file:///tmp/a.csv s", "PUT needs a stage, written as @"),
    ("PUT file:///tmp/a.csv @s PARALLEL = 100", "PARALLEL is 100, and Snowflake accepts values from 1 to 99"),
    ("PUT file:///tmp/a.csv @s SOURCE_COMPRESSION = LZMA", "SOURCE_COMPRESSION is LZMA"),
    ("PUT file:///tmp/a.csv @s AUTO_COMPRESS = 'yes'", "AUTO_COMPRESS takes TRUE or FALSE"),
    ("PUT file:///tmp/a.csv @s PATTERN = '.*'", "PATTERN isn't a PUT option"),
    ("GET @s file:///tmp/ PATTERN = '[a'", "PATTERN isn't a regular expression that compiles"),
    ("GET @s file:///tmp/ OVERWRITE = TRUE", "OVERWRITE isn't a GET option. Use PARALLEL or PATTERN"),
    ("GET @s file:///tmp/ FAST", "FAST isn't an option GET takes"),
    # other statements
    ("SELECT 1", "reads CREATE STAGE, CREATE FILE FORMAT, COPY INTO, PUT and GET statements only"),
    ("CREATE TABLE t (a INT)", "reads CREATE STAGE, CREATE FILE FORMAT, COPY INTO, PUT and GET statements only"),
    ("SELECT 'abc", "can't be read"),
]


@pytest.mark.parametrize("sql, expected", ERRORS, ids=[f"{i}-{s[:40]}" for i, (s, _) in enumerate(ERRORS)])
def test_each_rule_has_an_error_that_names_it(sql, expected):
    results = validate(sql)
    found = [m for r in results for m in errors(r)]
    assert any(expected in m for m in found), found
    assert not all(r.ok for r in results)


WARNINGS = [
    ("CREATE TEMPORARY STAGE s", "A temporary stage is dropped when the session ends"),
    ("CREATE STAGE s URL = 's3://b/prefix'", "ends without a slash"),
    ("CREATE STAGE s URL = 'azure://acct.dfs.core.windows.net/c/'", "names an Azure host other than"),
    ("CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_ROLE = 'arn')", "is the older way to reach a bucket"),
    ("CREATE STAGE s COPY_OPTIONS = (ON_ERROR = CONTINUE)", "says not to set copy options on a stage"),
    ("CREATE STAGE s FILE_FORMAT = (TYPE = CUSTOM)", "TYPE = CUSTOM marks unstructured data"),
    ("CREATE FILE FORMAT p TYPE = PARQUET SNAPPY_COMPRESSION = TRUE", "SNAPPY_COMPRESSION is deprecated"),
    ("COPY INTO t FROM 's3://b/prefix' STORAGE_INTEGRATION = i", "ends without a slash"),
    ("COPY INTO t FROM @s FILES = ('a.csv') PATTERN = '.*'", "FILES and PATTERN are both given"),
    ("COPY INTO t FROM @s FORCE = TRUE", "FORCE = TRUE loads files again"),
    ("COPY INTO t FROM @s FORCE = TRUE LOAD_UNCERTAIN_FILES = TRUE", "LOAD_UNCERTAIN_FILES adds nothing"),
    ("COPY INTO t FROM @s ENFORCE_LENGTH = FALSE TRUNCATECOLUMNS = TRUE", "one is enough"),
    ("COPY INTO t (a) FROM @s", "shows a column list only with a SELECT transform"),
    ("COPY INTO t FROM @s FILE_FORMAT = (TYPE = CSV) MATCH_BY_COLUMN_NAME = CASE_INSENSITIVE", "PARSE_HEADER = TRUE"),
    ("COPY INTO t FROM @s FILE_FORMAT = (TYPE = CSV FILE_EXTENSION = 'csv')", "only when unloading, and this COPY loads"),
    ("COPY INTO t FROM @s FILE_PROCESSOR = (SCANNER = 'x')", "FILE_PROCESSOR loads unstructured data"),
    ("COPY INTO @s/o/ FROM t FILE_FORMAT = (TYPE = CSV SKIP_HEADER = 1)", "only when loading, and this COPY unloads"),
    ("COPY INTO @s/o/ FROM t FILE_FORMAT = (TYPE = JSON)", "JSON unloads only from a single VARIANT"),
    ("COPY INTO @s/o.csv FROM t SINGLE = TRUE FILE_FORMAT = (TYPE = CSV FILE_EXTENSION = 'txt')",
     "FILE_EXTENSION is ignored when SINGLE = TRUE"),
    ("COPY INTO t FROM @elsewhere", "Stage @elsewhere isn't created in these statements"),
    ("COPY INTO t FROM @s FILE_FORMAT = (FORMAT_NAME = 'db.sch.fmt')",
     "File format db.sch.fmt isn't created in these statements"),
]


@pytest.mark.parametrize("sql, expected", WARNINGS, ids=[f"{i}-{s[:40]}" for i, (s, _) in enumerate(WARNINGS)])
def test_each_caution_is_a_warning_not_an_error(sql, expected):
    result = one(sql)
    assert any(expected in m for m in warnings(result)), result.findings
    assert result.ok, errors(result)


def test_an_unload_to_a_prefix_gets_no_slash_warning():
    result = one("COPY INTO 's3://b/out/run_' FROM t STORAGE_INTEGRATION = i")
    assert result.ok and not result.findings


# ---------------------------------------------------------------------------- ON_ERROR


@pytest.mark.parametrize("value, mode, extra", [
    ("CONTINUE", "CONTINUE", {}), ("'CONTINUE'", "CONTINUE", {}), ("skip_file", "SKIP_FILE", {}),
    ("ABORT_STATEMENT", "ABORT_STATEMENT", {}), ("SKIP_FILE_3", "SKIP_FILE", {"rows": 3}),
    ("'SKIP_FILE_25%'", "SKIP_FILE", {"percent": 25.0}), ("'SKIP_FILE_0.5%'", "SKIP_FILE", {"percent": 0.5}),
    ("'skip_file_100%'", "SKIP_FILE", {"percent": 100.0}),
])
def test_every_documented_on_error_form_is_read(value, mode, extra):
    result = one(f"COPY INTO t FROM @~ ON_ERROR = {value}")
    assert result.ok, errors(result)
    assert result.properties["on_error"] == {"mode": mode} | extra


def test_an_unquoted_percentage_on_error_inside_copy_options_also_needs_quotes():
    result = one("CREATE STAGE s COPY_OPTIONS = (ON_ERROR = SKIP_FILE_5%)")
    assert any("needs single quotes" in m for m in errors(result))


# ---------------------------------------------------------------------------- secrets

AWS_ID = "AKIAIOSFODNN7EXAMPLE"  # pragma: allowlist secret
AWS_SECRET = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"  # pragma: allowlist secret
AWS_SESSION = "FwoGZXIvYXdzEXAMPLESESSIONTOKENvalue"  # pragma: allowlist secret
SAS = "sv=2022-11-02&ss=b&srt=co&sp=rl&sig=EXAMPLEsignature0123456789"  # pragma: allowlist secret
MASTER = "eSx1EXAMPLEmasterKEYbase64value0123456789="  # pragma: allowlist secret
SECRETS = (AWS_ID, AWS_SECRET, AWS_SESSION, SAS, MASTER, "EXAMPLEsignature0123456789")

LEAKY = [
    (f"CREATE STAGE s URL = 's3://b/p/' CREDENTIALS = (AWS_KEY_ID = '{AWS_ID}' AWS_SECRET_KEY = '{AWS_SECRET}' "
    f"AWS_TOKEN = '{AWS_SESSION}')"),
    f"CREATE STAGE s URL = 'azure://a.blob.core.windows.net/c/' CREDENTIALS = (AZURE_SAS_TOKEN = '?{SAS}')",
    (f"CREATE STAGE s URL = 's3://b/p/' ENCRYPTION = (MASTER_KEY = '{MASTER}') CREDENTIALS = (AWS_KEY_ID = '{AWS_ID}' "
    f"AWS_SECRET_KEY = '{AWS_SECRET}')"),
    (f"CREATE STAGE s URL = 'azure://a.blob.core.windows.net/c/' ENCRYPTION = (TYPE = 'AZURE_CSE' MASTER_KEY = '{MASTER}') "
    f"STORAGE_INTEGRATION = i"),
    (f"COPY INTO t FROM 's3://b/p/' CREDENTIALS = (AWS_KEY_ID = '{AWS_ID}' AWS_SECRET_KEY = '{AWS_SECRET}') "
    f"COMMENT_COPY = '{AWS_SECRET}'"),
    f"COPY INTO 'azure://a.blob.core.windows.net/c/out/' FROM t CREDENTIALS = (AZURE_SAS_TOKEN = '{SAS}')",
    f"COPY INTO t FROM 'azure://a.blob.core.windows.net/c/p/?{SAS}'",
    f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = {AWS_ID} AWS_SECRET_KEY = \"{AWS_SECRET}\")",
    f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = '{AWS_ID}' AWS_SECRET_KEY = '{AWS_SECRET}",
    f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_SECRET_KEY = $${AWS_SECRET}$$)",
    f"CREATE STAGE s URL = 's3://b/' WAT CREDENTIALS = (AWS_KEY_ID = '{AWS_ID}' AWS_SECRET_KEY = '{AWS_SECRET}')",
    (f"CREATE STAGE s URL = 's3compat://b/p/' ENDPOINT = 'e' CREDENTIALS = (AWS_KEY_ID = '{AWS_ID}' "
    f"AWS_SECRET_KEY = '{AWS_SECRET}')"),
]


@pytest.mark.parametrize("sql", LEAKY, ids=range(len(LEAKY)))
def test_credentials_never_come_back(sql):
    for results in (validate(sql), validate(sql + "; SELECT 'unclosed")):
        dumped = json.dumps([r.to_dict() for r in results])
        for secret in SECRETS:
            assert secret not in dumped, secret
        assert REMOVED in results[0].text


def test_inline_keys_are_an_error_that_recommends_a_storage_integration():
    for sql in LEAKY[:3] + LEAKY[4:6] + LEAKY[7:11]:
        found = [m for r in validate(sql) for m in errors(r)]
        assert any("in plain text" in m and "Create a storage integration" in m for m in found), (sql, found)
    stage = validate(LEAKY[0])[0]
    assert stage.properties["CREDENTIALS"] == {"AWS_KEY_ID": REMOVED, "AWS_SECRET_KEY": REMOVED, "AWS_TOKEN": REMOVED}
    assert "AWS_KEY_ID = '[removed]'" in stage.text and "AWS_SECRET_KEY = '[removed]'" in stage.text
    azure = validate(LEAKY[1])[0]
    assert azure.properties["CREDENTIALS"] == {"AZURE_SAS_TOKEN": REMOVED}
    assert any("AZURE_SAS_TOKEN in plain text" in m for m in errors(azure))


def test_a_master_key_is_hidden_and_gets_a_warning():
    result = one(LEAKY[3])
    assert result.ok, errors(result)
    assert result.properties["ENCRYPTION"] == {"TYPE": "AZURE_CSE", "MASTER_KEY": REMOVED}
    assert any("client-side MASTER_KEY in plain text" in m for m in warnings(result))


def test_a_sas_token_in_a_storage_address_is_an_error_and_is_hidden():
    result = one(LEAKY[6])
    assert any("carries a query string, which can hold a SAS token" in m for m in errors(result))
    assert result.properties["URL"].endswith("?" + REMOVED)


def test_s3_compatible_keys_get_a_warning_since_no_storage_integration_exists_for_them():
    result = one(LEAKY[-1])
    assert result.ok, errors(result)
    assert any("no storage integration for S3-compatible storage" in m for m in warnings(result))


def test_unreadable_sql_with_a_key_still_hides_it():
    sql = f"CREATE STAGE s CREDENTIALS = (AWS_SECRET_KEY = '{AWS_SECRET}') COMMENT = 'unclosed"
    result = one(sql)
    assert AWS_SECRET not in json.dumps(result.to_dict())
    assert any("can't be read" in m for m in errors(result))


def test_a_secret_a_finding_echoes_is_removed_from_the_finding_too():
    # ON_ERROR's finding quotes its value; when that value is also an inline key, the finding mustn't carry it.
    key = "AKIAIOSFODNN7EXAMPLE"  # pragma: allowlist secret
    result = one(f"COPY INTO t FROM @s ON_ERROR = '{key}' CREDENTIALS = (AWS_KEY_ID = '{key}' AWS_SECRET_KEY = '{AWS_SECRET}')")
    echoed = [m for m in errors(result) if m.startswith("ON_ERROR is ")]
    assert echoed == [echoed[0]] and f"ON_ERROR is {REMOVED}," in echoed[0]
    assert key not in json.dumps(result.to_dict()) and AWS_SECRET not in json.dumps(result.to_dict())


def test_a_credential_shaped_value_outside_the_known_keys_goes_through_the_apps_redactor():
    result = one("CREATE STAGE s COMMENT = 'password=Hunter2notreal'")  # pragma: allowlist secret
    assert "Hunter2notreal" not in json.dumps(result.to_dict())


def test_a_value_shorter_than_four_characters_is_not_scrubbed_from_everything_else():
    # A one- to three-character secret would blank out common words; only longer values are replaced.
    assert slv._scrub("a tab and a stage", ["ab", "a", "abc"]) == "a tab and a stage"
    assert slv._scrub("a tab and a stage", ["stag"]) == f"a tab and a {REMOVED}e"


# Plain values the app-wide redactor wouldn't catch, so only this module's hiding is tested.
KEY, SECRET = "plainkeyvalue1234", "plainsecretvalue5678"  # pragma: allowlist secret
HIDDEN_ANYWAY = [
    f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID /* the key */ = '{KEY}' AWS_SECRET_KEY = '{SECRET}')",
    f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = -- the key\n '{KEY}' AWS_SECRET_KEY = '{SECRET}')",
    f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID // the key\n = '{KEY}' AWS_SECRET_KEY = '{SECRET}')",
    f'CREATE STAGE s URL = \'s3://b/\' CREDENTIALS = ("AWS_KEY_ID" = \'{KEY}\' "aws_secret_key" = \'{SECRET}\')',
    f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = > '{KEY}' AWS_SECRET_KEY => '{SECRET}')",
    f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID '{KEY}' AWS_SECRET_KEY = {SECRET[:12]})",
    # Not one value after the name: everything after it is hidden.
    f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = ('{KEY}') AWS_SECRET_KEY = '{SECRET}')",
    f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = CONCAT('{KEY}') AWS_SECRET_KEY = '{SECRET}')",
    f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = 'plain' || '{KEY}' AWS_SECRET_KEY = '{SECRET}')",
    f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = 1{KEY} AWS_SECRET_KEY = '{SECRET}')",
    f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = 1x.{KEY} AWS_SECRET_KEY = 9{SECRET})",
    f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = 1/* c */{KEY} AWS_SECRET_KEY = '{SECRET}')",
    f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = 12 {KEY} AWS_SECRET_KEY = '{SECRET}')",
    f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = '{KEY[:4]}' {KEY} AWS_SECRET_KEY = '{SECRET}')",
    # SQL the tokenizer can't read: everything after the first secret's name is hidden.
    f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID /* = '{KEY}' AWS_SECRET_KEY = '{SECRET}')",
    f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (\"AWS_KEY_ID\" = '{KEY}' AWS_SECRET_KEY = '{SECRET}') COMMENT = 'x",
]


@pytest.mark.parametrize("n", range(len(HIDDEN_ANYWAY)))
def test_a_secret_is_hidden_whatever_sits_between_its_name_and_its_value(n):
    results = validate(HIDDEN_ANYWAY[n])
    out = json.dumps([r.to_dict() for r in results])
    assert KEY not in out and SECRET not in out and SECRET[:12] not in out
    assert any("holds AWS_KEY_ID" in m for r in results for m in errors(r)), [errors(r) for r in results]
    if n < 6:  # one value each: only the two values are hidden, and the second name is still there
        assert results[0].text.count(REMOVED) == 2 and "aws_secret_key" in results[0].text.lower(), results[0].text
    elif n < 14:  # not one value: the rest of the statement after the name is hidden
        assert results[0].text.endswith(f"CREDENTIALS = (AWS_KEY_ID '{REMOVED}'"), results[0].text
    else:  # unreadable SQL: the rest after the first secret's name is hidden
        assert results[0].text.endswith(f"AWS_KEY_ID '{REMOVED}'") or results[0].text.endswith(f'"AWS_KEY_ID" \'{REMOVED}\''), results[0].text


def test_a_value_after_a_hidden_rest_is_hidden_from_the_findings_too():
    # ON_ERROR's finding quotes its value; after a secret's name with no single value, that value is hidden too.
    result = one(f"COPY INTO t FROM 's3://b/' CREDENTIALS = (AWS_KEY_ID = ('{KEY}')) ON_ERROR = '{SECRET}'")
    assert SECRET not in json.dumps(result.to_dict()) and any(m.startswith(f"ON_ERROR is {REMOVED}") for m in errors(result))


def test_unquoted_values_one_after_another_are_each_hidden_on_their_own():
    result = one(f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = {KEY} AWS_SECRET_KEY = {SECRET})")
    assert result.text == f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = '{REMOVED}' AWS_SECRET_KEY = '{REMOVED}')"


DOLLARS = "$" * 2


@pytest.mark.parametrize("sql", ["COPY INTO master_key_audit FROM @s FILE_FORMAT = (TYPE = CSV)",
                                 "COPY INTO t (aws_token_cache, master_key_id) FROM @s FILE_FORMAT = (TYPE = CSV)",
                                 'CREATE STAGE s URL = \'s3://b/\' COMMENT = \'x\' DIRECTORY = (ENABLE = TRUE) "AWS_KEY_ID_NOTE" = 1'])
def test_a_longer_name_that_starts_like_a_secrets_name_is_an_ordinary_name(sql):
    for result in validate(sql):
        assert REMOVED not in result.text and result.text == sql
        assert not any("plain text" in f.message for f in result.findings), [f.message for f in result.findings]


@pytest.mark.parametrize("run_in", ['"AWS_KEY_ID""{key}"', "AWS_KEY_ID{d}{key}{d}"])
def test_a_name_run_into_its_value_hides_it_and_the_rest(run_in):
    sql = "CREATE STAGE s URL = 's3://b/' CREDENTIALS = (" + run_in.format(key=KEY, d=DOLLARS) + f" AWS_SECRET_KEY = '{SECRET}')"
    result = one(sql)
    assert KEY not in json.dumps(result.to_dict()) and SECRET not in json.dumps(result.to_dict())
    assert result.text == f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = ( '{REMOVED}'"


def test_a_secret_name_with_nothing_after_it_hides_nothing_else():
    result = one("CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID = ) COMMENT = 'landing zone'")
    assert "'landing zone'" in result.text and REMOVED not in result.text


def test_an_address_query_string_is_hidden_and_repeated_schemes_stay_fast():
    import time
    result = one(f"CREATE STAGE s URL = 'azure://acct.blob.core.windows.net/c/?sv=2022&sig={KEY}'")
    assert KEY not in json.dumps(result.to_dict()) and f"/c/?{REMOVED}" in result.text
    assert "'s3://b/path/'" in one("CREATE STAGE s URL = 's3://b/path/'").text
    for sql in ("s3://" * 20000, "CREATE STAGE s URL = '" + "azure://" * 20000 + "'"):
        with gc_paused():
            start = time.thread_time()
            validate(sql)
            assert time.thread_time() - start < 2, "linear in the number of schemes"


def test_a_statement_with_too_many_credentials_isnt_read_and_hides_them_all():
    import time
    many = "CREATE STAGE s URL = 's3://b/' CREDENTIALS = (" + " ".join(f"AWS_KEY_ID = 'k{i:06d}'" for i in range(40000)) + ")"
    with gc_paused():
        start = time.thread_time()  # this thread's CPU, so another suite sharing the CPU doesn't count
        result = one(many)
        assert time.thread_time() - start < 5
    assert result.text == f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_KEY_ID '{REMOVED}'" and "k000001" not in json.dumps(result.to_dict())
    assert any(f"more than {slv.MAX_SECRETS} credentials" in m for m in errors(result)) and any("holds AWS_KEY_ID" in m for m in errors(result))
    at_cap = "CREATE STAGE s URL = 's3://b/' CREDENTIALS = (" + " ".join(f"AWS_KEY_ID = 'k{i:06d}'" for i in range(50)) + ")"
    assert slv.MAX_SECRETS == 50
    assert one(at_cap).kind == "stage" and "k000001" not in json.dumps(one(at_cap).to_dict())
    over_cap = at_cap[:-1] + " AWS_KEY_ID = 'k999999')"
    assert any(f"more than {slv.MAX_SECRETS} credentials" in m for m in errors(one(over_cap)))


def test_sql_over_the_size_cap_isnt_read_or_echoed():
    over = "CREATE STAGE s COMMENT = '" + "x" * slv.MAX_SQL + "'"
    (result,) = validate(over)
    assert result.text == "" and errors(result) == [(f"This SQL is longer than {slv.MAX_SQL:,} characters, more than "
                                                     "this check reads. Check it in smaller parts.")]
    assert validate("CREATE STAGE s COMMENT = '" + "x" * (slv.MAX_SQL - 40) + "'")[0].kind == "stage"


@pytest.mark.parametrize("depth", [1000, 5000])
def test_a_pattern_too_nested_to_compile_is_an_error_not_a_crash(depth):
    result = one("COPY INTO t FROM @s PATTERN = '" + "(" * depth + "a" + ")" * depth + "'")
    assert any("PATTERN is nested too deeply" in m for m in errors(result)), errors(result)


def test_a_statement_too_nested_to_read_is_reported_with_its_secrets_hidden(monkeypatch):
    # The backstop for any reader that recurses: the statement gets an error, the others still check.
    real = slv._statement

    def deep(text):
        if "CREDENTIALS" in text:
            raise RecursionError
        return real(text)

    monkeypatch.setattr(slv, "_statement", deep)
    bad, good = validate(f"CREATE STAGE s URL = 's3://b/' CREDENTIALS = (AWS_SECRET_KEY = '{AWS_SECRET}');"
                         "CREATE FILE FORMAT f TYPE = CSV")
    assert errors(bad) and errors(bad)[0] == slv._TOO_NESTED and bad.kind == "other"
    assert AWS_SECRET not in json.dumps(bad.to_dict()) and REMOVED in bad.text
    assert good.kind == "file_format" and not errors(good)


# ---------------------------------------------------------------------------- PUT and GET


def test_put_and_get_are_named_as_client_commands_the_sql_api_doesnt_run():
    put, get = validate("PUT 'file:///tmp/my data.csv' @~/in/ AUTO_COMPRESS = TRUE OVERWRITE = TRUE PARALLEL = 8;"
                        "GET @%t/out/ file:///tmp/dl/ PATTERN = '.*[.]gz'")
    assert put.kind == "put" and get.kind == "get"
    assert errors(put) == [("PUT is a client command that uploads files from this PC to a stage, and Snowflake's SQL "
                           "API doesn't run it, so the Snowflake engine here can't either. Run it from the Snowflake "
                           "CLI or a Snowflake driver, and keep the rest of the statements here.")]
    assert errors(get)[0].startswith("GET is a client command that downloads files from a stage to this PC")
    assert put.properties["local"] == "file:///tmp/my data.csv" and put.properties["stage"] == "@~/in/"
    assert get.properties["local"] == "file:///tmp/dl/" and get.properties["stage_kind"] == "table"


def test_put_and_get_with_an_external_stage_in_the_set_are_errors():
    _stage, put, get = validate("CREATE STAGE ext URL = 's3://b/' STORAGE_INTEGRATION = i;"
                                "PUT file:///tmp/a.csv @ext; GET @ext file:///tmp/")
    assert any("PUT works only with internal stages, and stage ext is external" in m for m in errors(put))
    assert any("GET works only with internal stages" in m for m in errors(get))
    _stage, put = validate("CREATE STAGE inside; PUT file:///tmp/a.csv @inside")
    assert not any("internal stages" in m for m in errors(put)) and put.properties["stage_resolved"] == "in these statements"


# ---------------------------------------------------------------------------- across statements


def test_stages_and_file_formats_resolve_within_the_set():
    results = validate(
        "CREATE FILE FORMAT db.sch.pq TYPE = PARQUET;"
        "CREATE STAGE db.sch.raw URL = 's3://b/raw/' STORAGE_INTEGRATION = i FILE_FORMAT = (FORMAT_NAME = 'pq');"
        "COPY INTO t FROM @raw MATCH_BY_COLUMN_NAME = CASE_INSENSITIVE;"
        "COPY INTO t FROM @db.sch.raw/2024/ FILE_FORMAT = (FORMAT_NAME = 'db.sch.pq');"
        "COPY INTO t FROM (SELECT $1:a FROM @RAW)")
    assert all(r.ok and not r.findings for r in results), [(r.name, r.findings) for r in results]
    _fmt, stage, by_stage, by_name, transform = results
    assert stage.properties["file_format_resolved"] == "in these statements"
    assert by_stage.properties["stage_resolved"] == "in these statements"
    assert by_stage.properties["file_format_type"] == "PARQUET"  # through the stage's FORMAT_NAME
    assert by_name.properties["file_format_resolved"] == "in these statements"
    assert transform.properties["stage_resolved"] == "in these statements"


def test_a_resolved_file_format_drives_the_type_rules():
    _fmt, copy, unload = validate("CREATE FILE FORMAT x TYPE = XML;"
                                  "COPY INTO t FROM @~ FILE_FORMAT = (FORMAT_NAME = 'x') MATCH_BY_COLUMN_NAME = CASE_SENSITIVE;"
                                  "COPY INTO @~/o/ FROM t FILE_FORMAT = (FORMAT_NAME = x)")
    assert any("this file format is XML" in m for m in errors(copy))
    assert any("unloads CSV, JSON or PARQUET files, and this file format is XML" in m for m in errors(unload))
    _stage, copy = validate("CREATE STAGE s FILE_FORMAT = (TYPE = CSV PARSE_HEADER = TRUE);"
                            "COPY INTO t FROM @s MATCH_BY_COLUMN_NAME = CASE_INSENSITIVE")
    assert copy.ok and not copy.findings  # the stage's inline CSV has PARSE_HEADER


def test_references_outside_the_set_are_warnings_that_they_must_exist_on_snowflake():
    stage, copy, put = validate("CREATE STAGE s FILE_FORMAT = (FORMAT_NAME = 'shared.fmts.csv');"
                                "COPY INTO t FROM @other.sch.landing FILE_FORMAT = (FORMAT_NAME = 'fmt');"
                                "PUT file:///tmp/a @nowhere")
    assert stage.ok and warnings(stage) == [
        ("File format shared.fmts.csv isn't created in these statements, so this check takes it to exist on Snowflake "
        "already. Make sure it does and that your role can use it.")]
    assert copy.ok and copy.properties["stage_resolved"] == "assumed on Snowflake"
    assert copy.properties["file_format_resolved"] == "assumed on Snowflake"
    assert any("Stage @other.sch.landing isn't created in these statements" in m for m in warnings(copy))
    assert any("File format fmt isn't created" in m for m in warnings(copy))
    assert any("Stage @nowhere isn't created" in m for m in warnings(put))


def test_user_and_table_stages_need_no_definition():
    for sql in ("COPY INTO t FROM @~", "COPY INTO t FROM @%t/sub/", "COPY INTO @~/o/ FROM t"):
        result = one(sql)
        assert result.ok and not result.findings and "stage_resolved" not in result.properties


def test_a_definition_after_its_use_and_a_duplicate_get_warnings():
    copy, fmt, stage, again = validate("COPY INTO t FROM @s FILE_FORMAT = (FORMAT_NAME = 'f');"
                                       "CREATE FILE FORMAT f TYPE = JSON; CREATE STAGE s; CREATE OR REPLACE STAGE s")
    assert any("Stage s is created after this statement" in m for m in warnings(copy))
    assert any("File format f is created after this statement" in m for m in warnings(copy))
    assert any("created more than once" in m for m in warnings(again))
    assert fmt.ok and stage.ok


def test_a_quoted_name_resolves_only_with_its_case():
    _stage, copy = validate('CREATE STAGE "raw"; COPY INTO t FROM @raw')
    assert any("isn't created in these statements" in m for m in warnings(copy))
    _stage, copy = validate('CREATE STAGE "raw"; COPY INTO t FROM @"raw"')
    assert not copy.findings


# ---------------------------------------------------------------------------- messages


def test_nothing_raises_on_unfinished_statements():
    for sql in ("CREATE", "CREATE STAGE", "CREATE STAGE s URL =", "CREATE STAGE s CREDENTIALS = (", "CREATE FILE FORMAT",
                "COPY INTO", "COPY INTO t FROM @", "COPY INTO t FROM @s/", "COPY INTO t FROM (", "COPY INTO @",
                "PUT", "PUT file://", "GET @s", "GET", "COPY INTO t FROM @s FILES = ('a'", "", "  ;  ;",
                "COPY INTO t FROM '@'", "COPY INTO t FROM '@s/a b/'", "COPY INTO t FROM @s ON_ERROR ="):
        validate(sql)
    assert validate("") == []
    assert one("COPY INTO t FROM '@s/a b/'").properties["stage"] == "@s/a b/"


GRAPHS = [
    ("COPY INTO t FROM @s FILE_FORMAT = (FORMAT_NAME = 'f'); CREATE FILE FORMAT f TYPE = XML; CREATE STAGE s;"
    "CREATE STAGE s; CREATE FILE FORMAT f TYPE = XML"),
    ("CREATE STAGE e URL = 's3://b/' STORAGE_INTEGRATION = i; PUT file:///a @e; GET @e file:///b/;"
    "COPY INTO t FROM @e FILE_FORMAT = (FORMAT_NAME = 'z') MATCH_BY_COLUMN_NAME = CASE_SENSITIVE"),
] + LEAKY


def test_every_message_is_a_plain_sentence_with_a_next_step():
    sqls = [s for s, *_ in GOOD + ERRORS + WARNINGS] + GRAPHS
    messages = {f.message for sql in sqls for r in validate(sql) for f in r.findings}
    assert len(messages) > 150
    for message in messages | {LABEL}:
        assert ":" not in message and ";" not in message, message
        assert message[0].isupper() or message[0] in "'\"", message
        assert message.endswith("."), message
        sentences = [s for s in message.split(". ") if s]
        assert len(sentences) >= 2, f"no next step in {message!r}"
        assert "Traceback" not in message and "Error(" not in message and REMOVED not in message
