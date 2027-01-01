"""Publish's "What Fabric will get": each cell as fabric_run.fabric_ipynb publishes it, marked added, changed or same."""

from __future__ import annotations

import pytest

from fabric_desktop import fabric_run
from fabric_desktop.fabric_run import SHIM_MARKER, fabric_ipynb, publish_preview

LAKEHOUSE = {
    "workspace_id": "11111111-1111-1111-1111-111111111111",
    "lakehouse_id": "22222222-2222-2222-2222-222222222222",
    "name": "Sales",
}


def code(source: str) -> dict:
    return {"type": "code", "source": source}


def published(cells: list[dict], lakehouse: dict | None) -> list[tuple[str, str]]:
    """The published cells' types and sources, the setup cell's first line only."""
    out = []
    for c in fabric_ipynb(cells, lakehouse)["cells"]:
        source = "".join(c["source"])
        out.append(
            (c["cell_type"], SHIM_MARKER if source.startswith(SHIM_MARKER) else source)
        )
    return out


def shown(preview: dict) -> list[tuple[str, str]]:
    """What the dialog says Fabric gets, in the same form as published()."""
    out = []
    for c in preview["cells"]:
        if c["mark"] == "added":
            out.append(("code", SHIM_MARKER))
        elif c["mark"] == "changed":
            out.append((c["after_type"], c["after"]))
        else:
            out.append((c["type"], c["source"]))
    return out


def test_a_python_notebook_gets_the_setup_cell_first_and_its_sql_as_lakehouse_sql():
    cells = [
        code(
            'from fabric_desktop import lakehouse\nsales = lakehouse.read_table("bronze.sales")'
        ),
        code(
            "%%sql\nSELECT region, SUM(amount) AS amount\nFROM bronze.sales GROUP BY region"
        ),
    ]
    preview = publish_preview(cells, LAKEHOUSE)
    assert preview["kind"] == "python" and preview["local_module"] == [1]
    added, same, changed = preview["cells"]
    assert (
        added["mark"] == "added"
        and added["source"].startswith(SHIM_MARKER + "\n")
        and added["source"].endswith("\n...")
    )
    assert len(added["source"].split("\n")) == 5  # the first four lines, then "..."
    assert same == {
        "position": 1,
        "type": "code",
        "language": "python",
        "mark": "same",
        "source": cells[0]["source"],
    }
    assert (
        changed["mark"] == "changed"
        and changed["change"] == "python_sql"
        and changed["position"] == 2
    )
    assert changed["before"] == cells[1]["source"]
    assert (
        changed["after"]
        == 'lakehouse.sql("SELECT region, SUM(amount) AS amount\\nFROM bronze.sales GROUP BY region")'
    )
    assert shown(preview) == published(cells, LAKEHOUSE)


def test_a_spark_notebook_gets_df_equals_sql_as_a_spark_sql_call():
    cells = [
        code("df = %sql SELECT * FROM silver.orders WHERE amount < 0"),
        code("display(df.limit(20))"),
    ]
    preview = publish_preview(cells, None)
    assert preview["kind"] == "spark" and preview["local_module"] == []
    changed, same = preview["cells"]
    assert (
        changed["change"] == "sql_magic"
        and changed["after"]
        == 'df = spark.sql("SELECT * FROM silver.orders WHERE amount < 0")'
    )
    assert same["mark"] == "same"
    assert shown(preview) == published(cells, None)


def test_a_notebook_that_needs_no_changes_is_all_same():
    cells = [
        code('df = spark.read.table("bronze.orders")'),
        code(
            'df.dropDuplicates(["order_id"]).write.mode("overwrite").saveAsTable("silver.orders")'
        ),
    ]
    preview = publish_preview(cells, LAKEHOUSE)
    assert [c["mark"] for c in preview["cells"]] == ["same", "same"] and preview[
        "kind"
    ] == "spark"
    assert shown(preview) == published(cells, LAKEHOUSE)


def test_each_change_is_named_and_cells_are_numbered_as_the_editor_numbers_them():
    # A %%sql cell whose _sqldf a later cell reads is kept as _sqldf; the %sql after that reader isn't.
    cells = [
        {"type": "markdown", "source": "# Orders"},
        code("%md\n## Notes"),
        code("%python\nx = 1"),
        code("%%sql\nSELECT * FROM t"),
        code("print(_sqldf.count())"),
        code("%sql\nSELECT 2"),
    ]
    preview = publish_preview(cells, None)
    by = {c["position"]: c for c in preview["cells"]}
    assert by[1]["mark"] == "same" and by[1]["language"] == "markdown"
    assert (
        by[2]["change"] == "markdown"
        and by[2]["after_type"] == "markdown"
        and by[2]["after"] == "## Notes"
    )
    assert by[3]["change"] == "python_header" and by[3]["after"] == "x = 1"
    assert by[4]["change"] == "sqldf" and by[4]["after"].startswith(
        '_sqldf = spark.sql("SELECT * FROM t")'
    )
    assert by[5]["mark"] == "same"
    assert (by[6]["change"], by[6]["from"], by[6]["to"]) == ("header", "%sql", "%%sql")
    assert shown(preview) == published(cells, None)


@pytest.mark.parametrize(
    "cells",
    [
        [
            code("from fabric_desktop import lakehouse\nimport pyspark"),
            code("%%sql\nSELECT 1"),
        ],  # Spark with the module
        [
            code("import fabric_desktop"),
            code("x = %sql SELECT 1"),
            code("%%sql\nSELECT 2"),
            code("_sqldf"),
        ],
        [
            code("%sql\nSELECT 1"),
            {"type": "markdown", "source": "text"},
            code("from fabric_desktop import lakehouse"),
        ],
    ],
)
def test_what_the_dialog_shows_is_what_publish_sends(cells):
    preview = publish_preview(cells, LAKEHOUSE)
    assert shown(preview) == published(cells, LAKEHOUSE)
    assert preview["local_module"] == [
        n for n, c in enumerate(cells, 1) if "fabric_desktop" in c["source"]
    ]


def test_without_a_lakehouse_no_setup_cell_is_added_even_when_a_cell_imports_the_module():
    cells = [code("from fabric_desktop import lakehouse")]
    preview = publish_preview(cells, None)
    assert [c["mark"] for c in preview["cells"]] == ["same"] and preview[
        "kind"
    ] == "spark"
    assert preview["local_module"] == [1]  # Export, Spark only still refuses it
    assert shown(preview) == published(cells, None)


def test_the_preview_reads_nothing_from_fabric(monkeypatch):
    # The setup cell's shown lines don't depend on the lakehouse's schemas, so no Fabric call is made for them.
    monkeypatch.setattr(fabric_run, "DFS_HOST", "unreachable.invalid")
    preview = publish_preview([code("from fabric_desktop import lakehouse")], LAKEHOUSE)
    assert "unreachable" not in preview["cells"][0]["source"]
