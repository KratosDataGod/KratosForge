"""Rename and fix them (WR-1167): the preview is what's written, nothing else is touched, and a file that
changed since the preview stops the whole write."""

import sys
import tomllib
import types

import pytest

from fabric_desktop.meta import rename_fix as rf
from fabric_desktop.meta.project import Project, validate
from fabric_desktop.service import Service


@pytest.fixture
def svc(tmp_path):
    s = Service(root=tmp_path / "app")
    s.meta_init(str(tmp_path / "crm"), "3")
    return s


def entity_path(svc, name):
    return svc._project().entities[name].path


def snapshot(root):
    """Every file under the project, by path, as bytes."""
    return {p: p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def apply_line(lines, text):
    """``text`` with the preview's line changes applied, in order, to its lines (numbers are in the new file)."""
    out = text.splitlines()
    for ln in lines:
        if ln["old"] is None:
            out.insert(ln["line"] - 1, ln["new"])
        else:
            assert out[ln["line"] - 1] == ln["old"], ln
            out[ln["line"] - 1] = ln["new"]
    return out


def test_the_preview_is_exactly_what_is_written(svc):
    project = svc._project()
    before = {n: entity_path(svc, n).read_text() for n in ("silver.orders", "gold.fact_sales")}
    plan = svc.meta_rename_preview("silver.orders", "customer_id", "cust_id")
    assert [f["entity"] for f in plan["files"]] == ["silver.orders", "gold.fact_sales"]
    assert plan["gate"] == [] and plan["skipped"] == []
    out = svc.meta_rename_apply("silver.orders", "customer_id", "cust_id", {f["entity"]: f["fingerprint"] for f in plan["files"]})
    assert out["errors"] == [] and out["written"] == [f["path"] for f in plan["files"]]
    for f in plan["files"]:
        assert entity_path(svc, f["entity"]).read_text().splitlines() == apply_line(f["lines"], before[f["entity"]])
    spec = tomllib.loads(entity_path(svc, "silver.orders").read_text())
    assert "cust_id" in spec["contract"]["columns"] and "customer_id" not in spec["contract"]["columns"]
    assert spec["source"]["rename"] == {"customer_id": "cust_id"}
    assert any(c.get("column") == "cust_id" and c.get("exists_in") == "silver.customers.customer_id"
               for c in spec.get("check", [])), "another table's column keeps its name"
    assert tomllib.loads(entity_path(svc, "gold.fact_sales").read_text())["source"]["rename"] == {"cust_id": "customer_id"}
    assert validate(Project(project.root)) == []


def test_only_the_ticked_entity_files_change_and_python_never(svc, tmp_path):
    root = svc._project().root
    (root / "transforms").mkdir(exist_ok=True)
    (root / "transforms" / "orders_hooks.py").write_text("def run(df, ctx):\n    return df.select('customer_id')\n")
    before = snapshot(root)
    plan = svc.meta_rename_preview("silver.orders", "customer_id", "cust_id")
    own = next(f for f in plan["files"] if f["entity"] == "silver.orders")
    svc.meta_rename_apply("silver.orders", "customer_id", "cust_id", {"silver.orders": own["fingerprint"]})
    after = snapshot(root)
    changed = {p for p in after if before.get(p) != after[p]} | (set(before) - set(after))
    assert changed == {entity_path(svc, "silver.orders")}


def test_a_file_changed_since_the_preview_stops_every_write(svc):
    root = svc._project().root
    plan = svc.meta_rename_preview("silver.orders", "customer_id", "cust_id")
    picks = {f["entity"]: f["fingerprint"] for f in plan["files"]}
    fact = entity_path(svc, "gold.fact_sales")
    fact.write_text(fact.read_text() + "\n# edited by hand\n")
    before = snapshot(root)
    with pytest.raises(rf.RenameFixError, match="changed since the preview, so nothing was written"):
        svc.meta_rename_apply("silver.orders", "customer_id", "cust_id", picks)
    assert snapshot(root) == before


def test_a_failed_write_puts_back_the_files_already_written(svc, monkeypatch):
    root = svc._project().root
    plan = svc.meta_rename_preview("silver.orders", "customer_id", "cust_id")
    before = snapshot(root)
    real = rf.write_bytes
    calls = []

    def second_fails(path, data):
        calls.append(path)
        if len(calls) == 2:
            raise OSError("disk full")
        real(path, data)
    monkeypatch.setattr(rf, "write_bytes", second_fails)
    with pytest.raises(OSError):
        svc.meta_rename_apply("silver.orders", "customer_id", "cust_id", {f["entity"]: f["fingerprint"] for f in plan["files"]})
    assert snapshot(root) == before


def test_line_endings_and_everything_else_on_a_line_are_kept(svc):
    path = entity_path(svc, "silver.orders")
    crlf = path.read_text().replace("\n", "\r\n").replace('customer_id = "int64"', 'customer_id = "int64"   # who ordered')
    path.write_bytes(crlf.encode())
    plan = svc.meta_rename_preview("silver.orders", "customer_id", "cust_id")
    svc.meta_rename_apply("silver.orders", "customer_id", "cust_id", {f["entity"]: f["fingerprint"] for f in plan["files"]})
    data = path.read_bytes()
    assert data.count(b"\r\n") == data.count(b"\n") and b'cust_id = "int64"   # who ordered\r\n' in data


def test_the_renamed_table_s_own_file_can_t_be_left_out(svc):
    plan = svc.meta_rename_preview("silver.orders", "customer_id", "cust_id")
    fact = next(f for f in plan["files"] if f["entity"] == "gold.fact_sales")
    with pytest.raises(rf.RenameFixError, match="can't be left out"):
        svc.meta_rename_apply("silver.orders", "customer_id", "cust_id", {"gold.fact_sales": fact["fingerprint"]})
    with pytest.raises(rf.RenameFixError, match="changed since the preview"):
        svc.meta_rename_apply("silver.orders", "customer_id", "cust_id", {"../x": "0"})
    with pytest.raises(rf.RenameFixError, match="Pick at least one"):
        svc.meta_rename_apply("silver.orders", "customer_id", "cust_id", {})


@pytest.mark.parametrize("new,match", [("cust id", "can't be a column name"), ("x;drop", "can't be a column name"),
                                       ("", "can't be a column name"), ("customer_id", "already has that name"),
                                       ("amount", "already has a column amount")])
def test_a_name_it_can_t_take_is_refused(svc, new, match):
    with pytest.raises(rf.RenameFixError, match=match):
        svc.meta_rename_preview("silver.orders", "customer_id", new)


def test_a_column_the_framework_or_python_makes_isn_t_renamed_here(svc):
    with pytest.raises(rf.RenameFixError, match="made by the framework"):
        svc.meta_rename_preview("silver.orders", "_run_id", "run_id")


def test_what_isn_t_fixed_is_left_for_the_person(svc):
    plan = svc.meta_rename_preview("silver.orders", "amount", "amount_usd")
    assert [f["entity"] for f in plan["files"]] == ["silver.orders"]
    assert [(i["name"], i["severity"]) for i in plan["left"]] == [("gold.fact_sales", "check")]


def test_a_file_a_line_change_can_t_follow_is_left_out_and_said(svc):
    path = entity_path(svc, "gold.fact_sales")
    text = path.read_text()
    assert "[source]" in text
    # A rename written as its own table: the one-line change can't follow it.
    path.write_text(text.replace("[source]", "[source.rename]\nzzz = \"yyy\"\n\n[source]", 1))
    plan = svc.meta_rename_preview("silver.orders", "customer_id", "cust_id")
    assert [f["entity"] for f in plan["files"]] == ["silver.orders"]
    assert plan["skipped"] and plan["skipped"][0]["entity"] == "gold.fact_sales"


def test_a_preview_leaves_the_import_path_and_the_loaded_transforms_as_they_were(svc):
    project = svc._project()  # the open project's folder is on the path, as in the app
    path_was = list(sys.path)
    live = types.ModuleType("transforms.live_hook")
    sys.modules["transforms.live_hook"] = live
    try:
        for _ in range(3):
            assert rf.preview(project, "silver.orders", "customer_id", "cust_id")["files"]
        assert sys.path == path_was
        assert sys.modules.get("transforms.live_hook") is live, "a run's loaded module isn't dropped"
    finally:
        sys.modules.pop("transforms.live_hook", None)


def test_sql_text_in_single_quotes_keeps_the_old_word(svc):
    path = entity_path(svc, "silver.orders")
    text = path.read_text()
    assert "status <> 'returned' or amount < 0" in text
    path.write_text(text.replace("status <> 'returned' or amount < 0", "status <> 'amount' or amount < 0 or note = 'it''s amount'"))
    plan = svc.meta_rename_preview("silver.orders", "amount", "gross")
    svc.meta_rename_apply("silver.orders", "amount", "gross", {f["entity"]: f["fingerprint"] for f in plan["files"]})
    assert "status <> 'amount' or gross < 0 or note = 'it''s amount'" in path.read_text()
    assert rf._swap("x = 'amount' and amount > 0", "amount", "gross") == "x = 'amount' and gross > 0"
    assert rf._swap("amount", "amount", "gross") == "gross"


def _source_line(svc, name, extra, **swap):
    """Add ``extra`` under the entity's [source] line, and make each ``old=new`` text swap."""
    path = entity_path(svc, name)
    text = path.read_text().replace('entity = "silver.orders"\n', f'entity = "silver.orders"\n{extra}\n', 1)
    for old, new in swap.items():
        text = text.replace(old, new)
    path.write_text(text)
    return path


def test_a_reader_whose_rename_already_uses_the_new_name_is_left_for_the_person(svc):
    _source_line(svc, "gold.fact_sales", 'rename = { cust_id = "cust_old" }')
    plan = svc.meta_rename_preview("silver.orders", "customer_id", "cust_id")
    assert [f["entity"] for f in plan["files"]] == ["silver.orders"]
    assert [s["entity"] for s in plan["skipped"]] == ["gold.fact_sales"]


def test_a_reader_that_already_renamed_the_column_now_renames_the_new_name(svc):
    path = _source_line(svc, "gold.fact_sales", 'rename = { customer_id = "cust" }', **{'on = "customer_id"': 'on = "cust"'})
    assert validate(svc._project()) == []
    plan = svc.meta_rename_preview("silver.orders", "customer_id", "cust_id")
    assert plan["gate"] == [] and plan["skipped"] == []
    svc.meta_rename_apply("silver.orders", "customer_id", "cust_id", {f["entity"]: f["fingerprint"] for f in plan["files"]})
    assert tomllib.loads(path.read_text())["source"]["rename"] == {"cust_id": "cust"}
    assert validate(svc._project()) == []


def test_the_gate_names_only_problems_the_change_would_add(svc):
    folder = entity_path(svc, "gold.fact_sales").parent
    (folder / "gold.broken.toml").write_text('name = "gold.broken"\nowner = "me"\n\n[source]\nentity = "gold.nope"\n\n'
                                             '[contract]\nkeys = ["a"]\n\n[contract.columns]\na = "int64"\n')
    assert validate(svc._project())  # the project already has problems
    assert svc.meta_rename_preview("silver.orders", "customer_id", "cust_id")["gate"] == []


def test_a_check_past_a_fixed_reader_isn_t_left_for_the_person(svc):
    folder = entity_path(svc, "gold.fact_sales").parent
    (folder / "gold.fact_copy.toml").write_text(
        'name = "gold.fact_copy"\nowner = "me"\n\n[source]\nentity = "gold.fact_sales"\n\n[contract]\nkeys = ["order_id"]\n\n'
        '[contract.columns]\norder_id = "int64"\ncustomer_sk = "int64"\n\n'
        '[[check]]\ncolumn = "order_id"\nnot_null = true\nunique = true\n\n[[check]]\ncolumn = "customer_sk"\nnot_null = true\n')
    project = svc._project()
    impact = rf.change_impact.column_impact(project, "silver.orders", "customer_id", "rename", "cust_id")
    assert any(i["entity"] == "gold.fact_copy" and i["severity"] == "check" for i in impact["items"])
    plan = svc.meta_rename_preview("silver.orders", "customer_id", "cust_id")
    assert "gold.fact_sales" in [f["entity"] for f in plan["files"]]
    assert plan["left"] == []  # gold.fact_copy reads customer_sk as it did, through the fixed reader
