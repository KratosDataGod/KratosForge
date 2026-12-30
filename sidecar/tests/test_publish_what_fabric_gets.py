"""What Fabric gets when a notebook is published, against what is saved here and in Git (WR-1156).

A notebook that uses ``fabric_desktop.lakehouse`` is published with one setup cell first, named for KratosForge,
and its %%sql cells become ``lakehouse.sql`` calls; any other notebook goes as saved. These tests pin that
difference exactly, so any other change to the published cells shows up here. The Fabric notebook (Spark only)
export adds nothing: it is the saved cells, or it stops by name when a cell needs the setup cell.

The first three tests are the Coverage lane's, with the setup cell's new first line."""

from __future__ import annotations

import json

import pytest

from fabric_desktop import notebook_files
from fabric_desktop import notebook_formats as nbf
from fabric_desktop.fabric_run import (
    SHIM_MARKER,
    fabric_ipynb,
    is_setup_cell,
)
from fabric_desktop.notebook_formats_service import NotebookFormatsMixin

LH = {
    "workspace_id": "ws1",
    "lakehouse_id": "lh1",
    "name": "Sales",
    "workspace_name": "Dev",
}
SETUP = "# KratosForge setup\n"


def _published(cells):
    return [
        ("".join(c["source"]), c["cell_type"]) for c in fabric_ipynb(cells, LH)["cells"]
    ]


def _exported(cells, lakehouse=None):
    return json.loads(nbf.export_text("fabric_ipynb", "Sales", cells, lakehouse))


def test_a_notebook_without_the_local_module_goes_as_saved():
    cells = [
        {"type": "code", "source": "df = spark.read.table('sales')"},
        {"type": "markdown", "source": "# Totals"},
        {
            "type": "code",
            "source": "%%sql\nSELECT region, SUM(amount) FROM sales GROUP BY region",
        },
    ]
    assert _published(cells) == [(c["source"], c["type"]) for c in cells]


def test_the_local_module_adds_exactly_one_setup_cell_first_and_rewrites_only_sql_cells():
    query = "SELECT * FROM sales"
    cells = [
        {
            "type": "code",
            "source": "from fabric_desktop import lakehouse\ndf = lakehouse.table('sales')",
        },
        {"type": "markdown", "source": "Sales by region"},
        {"type": "code", "source": f"%%sql\n{query}"},
    ]
    published = _published(cells)
    assert len(published) == len(cells) + 1
    assert published[0][1] == "code" and published[0][0].startswith(SETUP)
    assert sum(source.startswith(SETUP) for source, _ in published) == 1, (
        "one setup cell, only first"
    )
    assert published[1:] == [
        (cells[0]["source"], "code"),
        (cells[1]["source"], "markdown"),
        (f"lakehouse.sql({json.dumps(query)})", "code"),
    ]


def test_with_spark_too_the_setup_cell_is_the_only_difference():
    cells = [
        {
            "type": "code",
            "source": "from fabric_desktop import lakehouse\nspark.sql('SELECT 1')",
        },
        {"type": "code", "source": "%%sql\nSELECT 2"},
    ]
    published = _published(cells)
    assert published[0][0].startswith(SETUP)
    assert published[1:] == [(c["source"], "code") for c in cells], (
        "a Spark notebook keeps Fabric's own %%sql"
    )


def test_the_setup_cell_names_kratosforge_and_says_how_to_do_without_it():
    first = _published(
        [{"type": "code", "source": "from fabric_desktop import lakehouse"}]
    )[0][0]
    head = first.split("\n")[:3]
    assert head[0] == SHIM_MARKER == "# KratosForge setup"
    assert "Fabric Desktop" not in "\n".join(head)
    assert "KratosForge adds this cell when it publishes" in head[1]
    assert "It isn't in the copy on your PC" in head[2]
    assert "use Export > Fabric notebook, Spark only, in KratosForge" in head[2]


# Literal first lines, not SETUP_MARKERS: a notebook an earlier version published must stay readable
@pytest.mark.parametrize(
    "first_line", ["# KratosForge setup", "# Fabric Desktop setup"]
)
def test_a_setup_cell_from_this_or_an_earlier_version_is_dropped_when_read_back(
    first_line,
):
    nb = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {},
        "cells": [
            {
                "cell_type": "code",
                "source": f"{first_line}\nimport os",
                "metadata": {},
                "outputs": [],
                "execution_count": None,
            },
            {
                "cell_type": "code",
                "source": "print(1)",
                "metadata": {},
                "outputs": [],
                "execution_count": None,
            },
        ],
    }
    assert [c["source"] for c in notebook_files.read(nb)["cells"]] == ["print(1)"]
    assert is_setup_cell({"type": "code", "source": f"{first_line}\nx"})
    assert not is_setup_cell({"type": "markdown", "source": f"{first_line}\nx"})


def test_the_spark_only_export_is_the_saved_cells():
    cells = [
        {
            "type": "code",
            "source": "df = spark.read.table('sales')\nnotebookutils.fs.ls('Files')",
        },
        {"type": "markdown", "source": "# Totals"},
        {
            "type": "code",
            "source": "%%sql\nSELECT region, SUM(amount) FROM sales GROUP BY region",
        },
    ]
    nb = _exported(cells, LH)
    assert [("".join(c["source"]), c["cell_type"]) for c in nb["cells"]] == [
        (c["source"], c["type"]) for c in cells
    ]
    assert not any(
        is_setup_cell({"type": c["cell_type"], "source": "".join(c["source"])})
        for c in nb["cells"]
    )
    assert "fabric_desktop" not in nb["metadata"]
    assert nb["metadata"]["kernel_info"] == {"name": "synapse_pyspark"}
    assert nb["metadata"]["dependencies"]["lakehouse"]["default_lakehouse"] == "lh1"


def test_the_spark_only_export_writes_what_fabric_reads_differently_as_spark():
    cells = [
        {"type": "code", "source": "%sql\nSELECT 1"},
        {"type": "code", "source": "df = %sql SELECT 2"},
        {"type": "code", "source": "%%sql\nSELECT 3"},
        {"type": "code", "source": "_sqldf.show()"},
    ]
    sources = ["".join(c["source"]) for c in _exported(cells)["cells"]]
    assert (
        sources
        == [
            '_sqldf = spark.sql("SELECT 1")\ndisplay(_sqldf)',  # as Publish writes it: a later cell reads _sqldf
            'df = spark.sql("SELECT 2")',
            '_sqldf = spark.sql("SELECT 3")\ndisplay(_sqldf)',
            "_sqldf.show()",
        ]
    )


@pytest.mark.parametrize(
    ("sources", "named"),
    [
        (
            ["from fabric_desktop import lakehouse"],
            "because cell 1 imports fabric_desktop. In Fabric",
        ),
        (
            [
                "# Notes",
                "x = 1",
                "import fabric_desktop.lakehouse as lh",
                "from fabric_desktop import lakehouse",
            ],
            "because cells 3 and 4 import fabric_desktop. In Fabric",
        ),
    ],
)
def test_the_spark_only_export_stops_by_name_when_a_cell_needs_the_setup_cell(
    sources, named
):
    cells = [
        {"type": "markdown" if s.startswith("# ") else "code", "source": s}
        for s in sources
    ]
    with pytest.raises(
        ValueError, match="wasn't exported as a Fabric notebook \\(Spark only\\)"
    ) as caught:
        _exported(cells)
    assert named in str(caught.value)
    assert "spark.read.table" in str(caught.value) and "publish the notebook" in str(
        caught.value
    )


def test_the_spark_only_export_saves_a_new_ipynb_in_downloads(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "fabric_desktop.notebook_formats_service.known_folders.export_folder",
        lambda: tmp_path,
    )
    got = NotebookFormatsMixin().notebook_export(
        "Sales", [{"type": "code", "source": "spark.sql('SELECT 1')"}], "fabric_ipynb"
    )
    assert got["path"].endswith("Sales.ipynb") and got["format"] == "fabric_ipynb"
    assert (
        "".join(
            json.loads((tmp_path / "Sales.ipynb").read_text())["cells"][0]["source"]
        )
        == "spark.sql('SELECT 1')"
    )
