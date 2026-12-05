"""Result viewer paths that the batch 551 re-score showed no test checked: the Excel column limit, the
scatter sample, float and binary labels, hex in a CSV, the export notes' cap, a long header in Excel, and
the page's default sort direction."""

from __future__ import annotations

import datetime as dt
import io
import zipfile

import pyarrow as pa
import pytest

from fabric_desktop import frames
from fabric_desktop.frames import Frames


def held(table):
    f = Frames()
    return f, f.keep(table)


def test_one_column_past_excels_last_is_refused():
    table = pa.table({f"c{i}": pa.array([], pa.int8()) for i in range(frames.EXCEL_MAX_COLUMNS + 1)})
    f, fid = held(table)
    with pytest.raises(ValueError, match="at most 16,384 columns"):
        f.download(fid, "xlsx", "unused.xlsx")


def test_a_scatter_of_one_point_more_than_the_cap_is_sampled():
    n = frames.CHART_POINTS + 1
    f, fid = held(pa.table({"x": list(range(n)), "y": list(range(n))}))
    out = f.chart(fid, "scatter", x=0, y=1)
    assert out["sampled"] is True and out["total"] == 5001 and len(out["points"]) == 2500
    f2, fid2 = held(pa.table({"x": list(range(5000)), "y": list(range(5000))}))
    assert f2.chart(fid2, "scatter", x=0, y=1)["sampled"] is False


def test_every_float_width_is_labelled_double():
    assert frames.type_name(pa.float32()) == "double"
    assert frames.type_name(pa.float16()) == "double"
    assert frames.type_name(pa.float64()) == "double"


def test_binary_goes_into_a_csv_as_upper_case_hex(tmp_path):
    f, fid = held(pa.table({"b": pa.array([b"\x00\xff", None, b""], pa.binary())}))
    target = tmp_path / "out.csv"
    target.write_bytes(b"")
    f.download(fid, "csv", str(target))
    lines = target.read_bytes().decode("utf-8").splitlines()
    assert lines[0] == '"b"' and lines[1] == '"0x00FF"' and lines[3] == '"0x"'
    assert frames.csv_text([b"\x0a", None], pa.binary()).to_pylist() == ["0x0A", None]


def test_hex_bytes_is_0x_and_two_digits_a_byte():
    assert frames.hex_bytes(b"\xab\x01") == "0xAB01"
    assert frames.hex_bytes(memoryview(b"")) == "0x"


def _notes(count):
    notes = frames.ExportNotes(pa.schema([(f"c{i}", pa.string()) for i in range(count)]))
    for i in range(count):
        notes.add(f"c{i}", "blank")
    return notes.sentences()


def test_four_notes_show_and_a_fifth_folds_into_and_more():
    four = _notes(4)
    assert len(four) == 4 and four[-1].startswith("c3: ")
    five = _notes(5)
    assert len(five) == 4 and five[:3] == four[:3] and five[3] == "And 2 more notes like these."
    assert _notes(1) == ["c0: Excel shows an empty text and a NULL the same way, as an empty cell."]
    assert _notes(0) == []


def _sheet(names, rows, notes=None):
    sink = io.BytesIO()
    batch = pa.RecordBatch.from_pydict({n: [r[i] for r in rows] for i, n in enumerate(names)})
    frames.write_xlsx_batches(names, [batch], sink, notes=notes)
    with zipfile.ZipFile(io.BytesIO(sink.getvalue())) as z:
        return z.read("xl/worksheets/sheet1.xml").decode("utf-8")


def test_a_header_longer_than_a_cell_is_cut_without_a_note():
    name = "h" * (frames.EXCEL_CELL_CHARS + 5)
    xml = _sheet([name], [["x"]])
    assert "h" * frames.EXCEL_CELL_CHARS + "</t>" in xml


def test_a_short_text_is_not_noted_as_cut():
    notes = frames.ExportNotes(pa.schema([("a", pa.string())]))
    _sheet(["a"], [["short"], ["y" * (frames.EXCEL_CELL_CHARS + 1)]], notes)
    assert notes.sentences() == [
        "a: 1 text is longer than 32,767 characters, Excel's limit for a cell, so it's cut there."]


def test_a_page_sorts_ascending_unless_asked():
    f, fid = held(pa.table({"n": [3, 1, 2]}))
    assert f.page(fid, sort=0)["rows"] == [[1], [2], [3]]


def test_a_field_note_is_said_first_and_a_field_without_one_says_nothing():
    schema = pa.schema([pa.field("plain", pa.string()),
                        pa.field("w", pa.string(), metadata={frames.NOTE_KEY: b"read as text"})])
    notes = frames.ExportNotes(schema)
    notes.add("plain", "blank")
    assert notes.sentences() == [
        "w: read as text.", "plain: Excel shows an empty text and a NULL the same way, as an empty cell."]


def test_a_chart_value_keeps_six_decimals():
    f, fid = held(pa.table({"k": ["a"], "v": [0.12345678]}))
    out = f.chart(fid, "bar", x=0, y=1, agg="sum")
    assert out["series"][0]["values"] == [0.123457]


def test_a_csv_with_nothing_protected_has_no_notes(tmp_path):
    f, fid = held(pa.table({"s": ["plain"]}))
    target = tmp_path / "plain.csv"
    target.write_bytes(b"")
    out = f.download(fid, "csv", str(target))
    assert out["protected"] == 0 and out["notes"] == []
    f2, fid2 = held(pa.table({"s": ["=1+1"]}))
    target2 = tmp_path / "formula.csv"
    target2.write_bytes(b"")
    out2 = f2.download(fid2, "csv", str(target2))
    assert out2["protected"] == 1 and len(out2["notes"]) == 1 and out2["notes"][0]


def test_a_streamed_csv_batch_turns_only_binary_and_nested_columns_into_text():
    batch = pa.RecordBatch.from_pydict({"n": pa.array([1], pa.int64()), "b": pa.array([b"\x01"], pa.binary())})
    ready = frames.csv_ready_batch(batch)
    assert ready.schema.field("n").type == pa.int64() and ready.schema.field("b").type == pa.string()
    assert ready.column(1).to_pylist() == ["0x01"]
    assert frames.csv_ready_schema(batch.schema).field("n").type == pa.int64()


def test_nan_and_text_go_into_excel_as_text():
    xml = _sheet(["f", "s"], [[float("nan"), "word"]])
    assert '<c r="A2" t="inlineStr"><is><t xml:space="preserve">nan</t></is></c>' in xml
    assert '<c r="B2" t="inlineStr"><is><t xml:space="preserve">word</t></is></c>' in xml


def test_a_time_in_utc_and_one_in_another_zone_get_their_own_notes():
    notes = frames.ExportNotes(pa.schema([("u", pa.string()), ("z", pa.string())]))
    utc = dt.datetime(2024, 5, 1, 12, 0, tzinfo=dt.timezone.utc)
    zoned = dt.datetime(2024, 5, 1, 12, 0, tzinfo=dt.timezone(dt.timedelta(hours=2)))
    _sheet(["u", "z"], [[utc, zoned]], notes)
    assert notes.sentences() == [
        "u: Excel has no time zones, so these times are saved as clock times in UTC.",
        "z: Excel has no time zones, so these times are saved as their clock time, without the zone."]


def test_a_time_with_milliseconds_gets_the_millisecond_style():
    xml = _sheet(["t"], [[dt.datetime(2024, 1, 1, 0, 0, 0, 5000)], [dt.datetime(2024, 1, 1)]])
    assert '<c r="A2" s="4">' in xml and '<c r="A3" s="2">' in xml


def test_excels_first_moment_and_day_are_dates():
    xml = _sheet(["t", "d"], [[dt.datetime(1900, 1, 1), dt.date(1900, 1, 1)]])
    assert '<c r="A2" s="2"><v>1.0</v></c>' in xml and '<c r="B2" s="3"><v>1</v></c>' in xml


def test_notes_follow_the_columns_order_not_the_order_found():
    notes = frames.ExportNotes(pa.schema([("a", pa.string()), ("b", pa.string())]))
    notes.add("b", "blank")
    notes.add("a", "cut")
    assert [s.split(":")[0] for s in notes.sentences()] == ["a", "b"]


def test_a_histogram_of_text_asks_for_a_number_without_offering_a_count():
    f, fid = held(pa.table({"s": ["a"]}))
    with pytest.raises(ValueError) as got:
        f.chart(fid, "histogram", y=0)
    assert str(got.value) == "'s' isn't a number column. Pick a number column for Values."
    with pytest.raises(ValueError) as got:
        f.chart(fid, "bar", x=0, y=0, agg="sum")
    assert str(got.value).endswith("for Values, or count rows.")


def test_a_result_of_exactly_a_sheets_rows_goes_to_excel(monkeypatch, tmp_path):
    wrote = []
    monkeypatch.setattr(frames, "write_xlsx", lambda table, sink: wrote.append(table.num_rows))
    f, fid = held(pa.table({"n": pa.array([0] * frames.EXCEL_MAX_ROWS, pa.int8())}))
    target = tmp_path / "x.xlsx"
    target.write_bytes(b"")
    f.download(fid, "xlsx", str(target))
    assert wrote == [frames.EXCEL_MAX_ROWS]


def test_a_finite_float_goes_into_excel_as_a_number():
    xml = _sheet(["f", "i"], [[1.5, 7]])
    assert '<c r="A2"><v>1.5</v></c>' in xml and '<c r="B2"><v>7</v></c>' in xml
