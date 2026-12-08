"""opportunities/inventory.py paths that the batch 549 re-score showed no test pinned: notebook definitions
in Fabric's .sql and .scala source form, the refusals of a damaged or unknown notebook definition, and the
default lakehouse an .ipynb definition names."""

from __future__ import annotations

import base64
import json

import pytest

from fabric_desktop.opportunities import inventory

SQL = """-- Fabric notebook source

-- METADATA ********************

-- META {
-- META   "dependencies": {
-- META     "lakehouse": {
-- META       "default_lakehouse": "lh-1"
-- META     }
-- META   }
-- META }

-- MARKDOWN ********************

-- # Title

-- CELL ********************

SELECT 1

-- CELL ********************

SELECT 2
"""


def _b64(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def _definition(path: str, payload, payload_type: str = "InlineBase64") -> dict:
    return {"definition": {"parts": [{"path": path, "payload": payload, "payloadType": payload_type}]}}


def _ipynb(doc) -> dict:
    return _definition("notebook-content.ipynb", _b64(json.dumps(doc)))


def test_a_sql_notebook_gives_its_code_cells_and_default_lakehouse():
    assert inventory.notebook_content(_definition("notebook-content.sql", _b64(SQL))) == (
        ["%%sql\nSELECT 1", "%%sql\nSELECT 2"], "lh-1")


def test_a_sql_notebook_without_a_default_lakehouse_has_none():
    text = SQL.replace('"default_lakehouse": "lh-1"', '"other": "x"')
    assert inventory.notebook_content(_definition("notebook-content.sql", _b64(text))) == (
        ["%%sql\nSELECT 1", "%%sql\nSELECT 2"], None)


def test_a_scala_notebook_is_read_by_the_same_reader():
    text = SQL.replace("-- ", "// ").replace("--\n", "//\n").replace("SELECT", "val x =")
    cells, lakehouse = inventory.notebook_content(_definition("notebook-content.scala", _b64(text)))
    assert cells == ["%%spark\nval x = 1", "%%spark\nval x = 2"] and lakehouse == "lh-1"


def test_a_sql_file_without_fabrics_header_is_refused_naming_80_characters_of_its_path():
    path = "notebook-content" + "x" * 100 + ".sql"
    with pytest.raises(ValueError) as err:
        inventory.notebook_content(_definition(path, _b64("SELECT 1\n")))
    assert str(err.value) == f"{path[:80]} doesn't start with Fabric's notebook source header"


def test_a_format_this_doesnt_read_is_refused_naming_80_characters_of_its_path():
    path = "notebook-content" + "y" * 100 + ".r"
    with pytest.raises(ValueError) as err:
        inventory.notebook_content(_definition(path, _b64("x <- 1\n")))
    assert str(err.value) == f"{path[:80]} isn't a notebook format this reads (.ipynb, .py, .sql or .scala)"


@pytest.mark.parametrize("payload", [None, 5, "abc", "not base64!"])
def test_a_payload_that_isnt_whole_base64_is_refused(payload):
    with pytest.raises(ValueError, match="didn't send it as whole base64") as err:
        inventory.notebook_content(_definition("notebook-content.py", payload))
    assert err.type is ValueError


@pytest.mark.parametrize("doc", [[1, 2], "text", {"cells": "abc"}, {"cells": {"a": 1}}])
def test_an_ipynb_that_isnt_an_object_with_a_cells_list_is_refused(doc):
    with pytest.raises(ValueError) as err:
        inventory.notebook_content(_ipynb(doc))
    assert str(err.value) == "the notebook has no cells list"


def test_an_ipynb_nested_too_deep_is_refused():
    text = "[" * 200_000 + "]" * 200_000
    with pytest.raises(ValueError) as err:
        inventory.notebook_content(_definition("notebook-content.ipynb", _b64(text)))
    assert str(err.value) == "the notebook is nested too deep to be a notebook"


def test_an_ipynb_cell_that_isnt_an_object_is_refused():
    with pytest.raises(ValueError) as err:
        inventory.notebook_content(_ipynb({"cells": [{"cell_type": "code", "source": "1"}, "x"]}))
    assert str(err.value) == "a cell in the notebook isn't an object"


def _with_lakehouse(value) -> dict:
    return {"metadata": {"dependencies": {"lakehouse": {"default_lakehouse": value}}},
            "cells": [{"cell_type": "code", "source": "1"}]}


def test_an_ipynb_names_its_default_lakehouse():
    assert inventory.notebook_content(_ipynb(_with_lakehouse("lh-9"))) == (["1"], "lh-9")


@pytest.mark.parametrize("value", ["", 5, ["lh"], None])
def test_an_ipynb_default_lakehouse_that_isnt_a_name_is_none(value):
    assert inventory.notebook_content(_ipynb(_with_lakehouse(value))) == (["1"], None)
