"""Kill tests for notebook_formats.py (docs/quality/mutation/batch-655.md).

Breakpoints written to Fabric source move up past the blank lines that don't read back, except in a
cell written as # MAGIC lines, where they do read back. A METADATA block takes a code cell away from
the notebook's own language only when it names a language, and only for the cell just before it.
Databricks' %sh -e stays %sh -e. A markdown line of exactly 80 characters that reads as a marker is
quoted whole.
"""

from __future__ import annotations

import re

import pytest

from fabric_desktop import notebook_formats as nbf


def _round_trip(cells):
    return nbf.parse_source(nbf.to_fabric_py(cells), "notebook-content.py")["cells"]


def test_breakpoints_move_up_past_the_blank_lines_before_the_code():
    (back,) = _round_trip([{"type": "code", "source": "\n\nx = 1\ny = 2", "meta": {"breakpoints": [4]}}])
    assert back == {"type": "code", "source": "x = 1\ny = 2", "meta": {"breakpoints": [2]}}


def test_breakpoints_stay_on_their_line_in_a_cell_written_as_magic_lines():
    source = "\nx = 1\n" + nbf.FABRIC_CELL + "\ny = 2"  # would split the cell, so it is written as # MAGIC
    (back,) = _round_trip([{"type": "code", "source": source, "meta": {"breakpoints": [4]}}])
    assert back == {"type": "code", "source": source, "meta": {"breakpoints": [4]}}


def _sql(*blocks: str) -> list[dict]:
    text = "-- Fabric notebook source\n\n" + "\n".join(blocks)
    return nbf.parse_source(text, "notebook-content.sql")["cells"]


CELL = "-- CELL ********************\n\n{}\n"
META = "-- METADATA ********************\n\n-- META {{\n-- META   {}\n-- META }}\n"


def test_metadata_without_a_language_leaves_the_cell_in_the_notebook_s_language():
    cells = _sql(CELL.format("SELECT 2"), META.format('"fabric_desktop": {"breakpoints": [1]}'))
    assert cells == [{"type": "code", "source": "%%sql\nSELECT 2", "meta": {"breakpoints": [1]}}]


def test_a_language_in_metadata_takes_only_its_own_cell_out_of_the_notebook_s_language():
    cells = _sql(CELL.format("SELECT 1"), CELL.format("x = 2"), META.format('"language": "python"'))
    assert [c["source"] for c in cells] == ["%%sql\nSELECT 1", "x = 2"]


def test_databricks_sh_dash_e_stays_sh_dash_e():
    parsed = nbf.parse_source("# Databricks notebook source\n# MAGIC %sh -e\n# MAGIC ls\n# MAGIC pwd\n", "nb.py")
    assert parsed["cells"][0]["source"] == "%sh -e\nls\npwd"


def test_a_marker_line_of_exactly_80_characters_is_quoted_whole():
    bad = nbf.FABRIC_CELL[2:].ljust(80)
    assert len(bad) == 80
    with pytest.raises(ValueError, match=re.escape(repr(bad))):
        nbf.to_fabric_py([{"type": "markdown", "source": f"text\n{bad}"}])
    longer = bad + " "
    with pytest.raises(ValueError, match=re.escape(repr(longer[:77] + "..."))):
        nbf.to_fabric_py([{"type": "markdown", "source": f"text\n{longer}"}])
