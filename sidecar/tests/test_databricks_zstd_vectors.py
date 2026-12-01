"""WR-330: zstd_compress, zstd_decompress, try_zstd_decompress, vector_sum and vector_avg in a Databricks SQL cell,
checked against the examples on each one's page in Databricks' SQL reference."""

from __future__ import annotations

import duckdb
import pytest

from fabric_desktop import databricks_bytes, databricks_coverage

SPARKS = "Apache Spark " * 10
FRAME = "KLUv/SCCpQAAaEFwYWNoZSBTcGFyayABABLS+QU="  # Databricks' zstd_compress(repeat("Apache Spark ", 10))


def rows(code: str) -> list:
    return databricks_coverage.run(code, databricks_coverage.connect())


@pytest.mark.parametrize(("code", "want"), [
    ('SELECT base64(zstd_compress(repeat("Apache Spark ", 10)))', FRAME),
    ('SELECT base64(zstd_compress(repeat("Apache Spark ", 10), 3, false))', FRAME),
    ('SELECT string(zstd_decompress(zstd_compress("Apache Spark")))', "Apache Spark"),
    (f'SELECT string(zstd_decompress(unbase64("{FRAME}")))', SPARKS),
    (f'SELECT string(try_zstd_decompress(unbase64("{FRAME}")))', SPARKS),
    ('SELECT string(try_zstd_decompress(zstd_compress("Apache Spark")))', "Apache Spark"),
    ('SELECT try_zstd_decompress("invalid input")', None),
    ("SELECT try_zstd_decompress(x'')", None),
    ("SELECT hex(zstd_decompress(zstd_compress(x'00FF10', 22)))", "00FF10"),
    ("SELECT string(zstd_decompress(zstd_compress('é€😀', 1)))", "é€😀"),
    ("SELECT typeof(zstd_compress('a'))", "binary"),
])
def test_zstd_gives_databricks_documented_values(code, want):
    assert rows(code) == [[want]]


def test_a_stream_frame_is_read_too():
    import pyarrow as pa
    sink = pa.BufferOutputStream()
    with pa.CompressedOutputStream(sink, "zstd") as stream:  # a frame with no content size, as streaming writes
        stream.write(SPARKS.encode())
    frame = sink.getvalue().to_pybytes().hex()
    assert rows(f"SELECT string(zstd_decompress(unhex('{frame}')))") == [[SPARKS]]


def test_null_gives_null():
    assert rows("SELECT zstd_compress(NULL), zstd_compress('a', NULL), zstd_decompress(NULL), "
                "try_zstd_decompress(NULL)") == [[None, None, None, None]]


@pytest.mark.parametrize(("code", "says"), [
    ("SELECT zstd_decompress(x'DEADBEEF')", "INVALID_PARAMETER_VALUE.ZSTD_DECOMPRESS_INPUT"),
    ("SELECT zstd_decompress(x'')", "INVALID_PARAMETER_VALUE.ZSTD_DECOMPRESS_INPUT"),
    ("SELECT zstd_decompress(x'28B52FFD2082A500006841706163686520537061')", "INVALID_PARAMETER_VALUE.ZSTD_DECOMPRESS_INPUT"),  # cut short
    ("SELECT zstd_compress('a', 0)", "level from 1 to 22"),
    ("SELECT zstd_compress('a', 23)", "level from 1 to 22"),
    ("SELECT zstd_compress('a', 3, s) FROM VALUES (true) AS t(s)", "streaming_mode true"),
])
def test_what_databricks_stops_on_stops_here(code, says):
    with pytest.raises((duckdb.Error, ValueError), match=says):
        rows(code)


def test_streaming_mode_written_true_is_refused_before_anything_runs():
    with pytest.raises(ValueError, match="can't run on this PC the way it runs in Databricks.*stream frame"):
        rows("SELECT zstd_compress('a', 3, true)")


@pytest.mark.parametrize("code", ["SELECT zstd_compress()", "SELECT zstd_compress('a', 3, false, 1)",
                                  "SELECT zstd_decompress(x'00', 3)"])
def test_the_wrong_number_of_arguments_stops(code):
    with pytest.raises(ValueError, match="takes"):
        rows(code)


def test_a_value_that_decompresses_past_the_limit_stops(monkeypatch):
    monkeypatch.setattr(databricks_bytes, "_ZSTD_MOST", 100)
    compressed = databricks_bytes.zstd("compress", ("x" * 101).encode().hex(), 3, False)
    with pytest.raises(ValueError, match="more than 64 MiB"):
        databricks_bytes.zstd("decompress", compressed, 3, False)
    assert databricks_bytes.zstd("decompress", databricks_bytes.zstd("compress", "00" * 100, 3, False), 3,
                                 False) == "00" * 100


def test_a_bomb_past_the_real_limit_stops():
    """Security QC: 64 MiB of zeros compresses to a few KB; one byte more than the limit stops with the message."""
    import pyarrow as pa
    bomb = bytes(pa.Codec("zstd", 19).compress(b"\0" * (databricks_bytes._ZSTD_MOST + 1), asbytes=True))
    assert len(bomb) < 64 << 10
    with pytest.raises(ValueError, match="more than 64 MiB"):
        databricks_bytes.zstd("decompress", bomb.hex(), 3, False)
    with pytest.raises(ValueError, match="more than 64 MiB"):
        databricks_bytes.zstd("try_decompress", bomb.hex(), 3, False)


# vector_sum's and vector_avg's pages show results for a vector_data table they don't list; these tables give
# every one of those results
SUMS = ("FROM VALUES ('A', array(1.0f, 2.0f, 3.0f)), ('A', array(4.0f, 5.0f, 6.0f)), ('B', array(1.0f, 1.0f, 1.0f)), "
        "('B', array(4.0f, 2.0f, 4.0f)) AS vector_data(category, embedding)")
MEANS = ("FROM VALUES ('A', array(2.0f, 4.0f, 6.0f)), ('A', array(4.0f, 8.0f, 12.0f)), "
         "('B', array(1.0f, 2.0f, 3.0f)), ('B', array(3.0f, 6.0f, 9.0f)) AS vector_data(category, embedding)")


def floats(*values: float) -> list[str]:
    return [f"float:{v:g}" for v in values]


def test_vector_sum_and_vector_avg_give_databricks_documented_values():
    assert rows(f"SELECT category, vector_sum(embedding) {SUMS} GROUP BY category ORDER BY category") == [
        ["A", floats(5, 7, 9)], ["B", floats(5, 3, 5)]]
    assert rows(f"SELECT vector_sum(embedding) {SUMS}") == [[floats(10, 10, 14)]]
    assert rows(f"SELECT category, vector_avg(embedding) {MEANS} GROUP BY category ORDER BY category") == [
        ["A", floats(3, 6, 9)], ["B", floats(2, 4, 6)]]
    assert rows(f"SELECT vector_avg(embedding) {MEANS}") == [[floats(2.5, 5, 7.5)]]
    assert rows(f"SELECT typeof(vector_sum(embedding)), typeof(vector_avg(embedding)) {SUMS}") == [
        ["array<float>", "array<float>"]]


def test_null_vectors_and_vectors_with_a_null_are_left_out():
    extra = SUMS.replace(" AS vector_data", ", ('A', NULL), ('A', array(100.0f, NULL, 1.0f)) AS vector_data")
    assert rows(f"SELECT vector_sum(embedding), vector_avg(embedding) {extra} WHERE category = 'A'") == [
        [floats(5, 7, 9), floats(2.5, 3.5, 4.5)]]


@pytest.mark.parametrize("where", ["WHERE false", "WHERE embedding IS NULL",
                                   "WHERE category = 'C'"])
def test_a_group_with_no_valid_vector_gives_null(where):
    table = SUMS.replace(" AS vector_data", ", ('C', array(1.0f, NULL)), ('C', NULL) AS vector_data")
    assert rows(f"SELECT vector_sum(embedding), vector_avg(embedding) {table} {where}") == [[None, None]]


def test_empty_vectors_give_an_empty_vector():
    assert rows("SELECT vector_sum(v), vector_avg(v) FROM VALUES (array()), (array()) AS t(v)") == [[[], []]]


def test_filter_picks_the_rows():
    assert rows(f"SELECT vector_sum(embedding) FILTER (WHERE category = 'B'), "
                f"vector_avg(embedding) FILTER (WHERE category = 'A'), count(*) {SUMS}") == [
        [floats(5, 3, 5), floats(2.5, 3.5, 4.5), 4]]


def test_vectors_of_different_lengths_stop_with_databricks_error_class():
    with pytest.raises(duckdb.Error, match="VECTOR_DIMENSION_MISMATCH"):
        rows("SELECT vector_sum(v) FROM VALUES (array(1.0f)), (array(1.0f, 2.0f)) AS t(v)")


@pytest.mark.parametrize("code", [
    f"SELECT vector_sum(embedding) OVER (PARTITION BY category) {SUMS}",
    f"SELECT vector_avg(embedding) OVER () {SUMS}",
])
def test_over_a_window_is_refused_by_name(code):
    with pytest.raises(ValueError, match="not over a window"):
        rows(code)
