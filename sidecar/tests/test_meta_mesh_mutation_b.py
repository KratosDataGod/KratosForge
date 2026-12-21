"""meta/mesh.py paths that mutation testing (batch 553, a re-score of batches 12 and 37) showed no test
checked: a promise of envs only, an hour-long promise, accepts that match, a product's own title, a written
product without a version, reads and locations the save gate passes, three reasons in a status, the columns
a port still needs described, and which readers a change window counts."""

from __future__ import annotations

import pytest

from fabric_desktop.meta import mesh
from fabric_desktop.meta.templates import init_project


@pytest.fixture
def proj(tmp_path):
    return init_project(tmp_path / "project", "3", "Chris", True)


def put(p, rel, text):
    path = p.root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_a_promise_of_only_envs_promises_nothing():
    assert mesh.product_promise({"envs": ["prod"]}) is None
    assert mesh.product_promise({"within_hours": 2, "envs": ["prod"]})["envs"] == ["prod"]


def test_a_promise_within_one_hour_or_less_is_allowed():
    assert mesh.promise_problems("products/x", {"within_hours": 1}) == []
    assert mesh.promise_problems("products/x", {"within_hours": 0.5}) == []
    assert mesh.promise_problems("products/x", {"within_hours": 0}) == [
        "products/x: promise within_hours must be a number of hours above 0"]


def test_a_version_inside_accepts_is_accepted_as_true():
    assert mesh.accepts_version("2", 2) is True
    assert mesh.accepts_version("2-3", "3") is True
    assert mesh.accepts_version("2+", 9) is True
    assert mesh.accepts_version("2-3", 4) is False
    assert mesh.accepts_version("2", "two") is False


def test_a_products_own_title_is_kept(proj):
    put(proj, "metadata/products/orders.toml",
        'name = "orders"\ntitle = "All orders"\n[[port]]\nname = "main"\nentity = "silver.orders"\n')
    proj.reload()
    assert proj.products["orders"].summary()["title"] == "All orders"


def test_a_product_written_without_a_version_is_version_1(tmp_path):
    text = mesh.write_product(tmp_path, {"name": "orders", "ports": [{"name": "m", "entity": "silver.orders"}]}).read_text()
    assert "version = 1\n" in text


def test_a_link_with_good_reads_and_a_onelake_location_passes_and_a_bad_read_doesnt(proj):
    put(proj, "metadata/links/crm.toml",
        'alias = "crm"\nproduct = "crm/customers"\nport = "main"\n[reads]\ndev = "test"\n'
        '[location.prod]\ntable = "abfss://w@onelake.dfs.fabric.microsoft.com/l/Tables/t"\n')
    proj.reload()
    assert mesh.validate(proj) == []
    put(proj, "metadata/links/crm.toml",
        'alias = "crm"\nproduct = "crm/customers"\nport = "main"\n[reads]\ndev = "staging"\n')
    proj.reload()
    assert "links/crm: reads maps your environment to the product's (dev, test or prod)" in mesh.validate(proj)


def test_a_status_with_three_reasons_counts_one_more(proj):
    ents = ("silver.orders", "silver.customers", "gold.fact_sales")
    put(proj, "metadata/products/orders.toml", 'name = "orders"\nstatus = "published"\n' + "".join(
        f'[[port]]\nname = "p{i}"\nentity = "{e}"\n' for i, e in enumerate(ents)))
    proj.reload()
    [status] = mesh.product_statuses(proj, [{"state": "open", "kind": "run_failed", "name": e} for e in ents])
    assert status["why"] == "Load failed: silver.orders; Load failed: silver.customers and 1 more"


def test_a_port_names_at_most_five_undescribed_columns_and_says_column_for_one(proj, monkeypatch):
    cols = {f"c{i}": "string" for i in range(7)}
    real = mesh.merged_catalog

    def catalog(project, e, saved):
        out = real(project, e, saved)
        out["description"] = "Orders"
        out["columns"] = [{"name": c, "description": ""} for c in want]
        return out

    monkeypatch.setattr(mesh, "merged_catalog", catalog)
    put(proj, "metadata/products/orders.toml",
        'name = "orders"\nstatus = "published"\naccess = "public"\ndescription = "Orders"\nowner = "ana"\n'
        '[[port]]\nname = "main"\nentity = "silver.orders"\n')
    proj.reload()
    want = ["c0"]
    assert mesh.publish_problems(proj, {}) == [
        "silver.orders: port orders.main needs a description on 1 column (c0)"]
    want = list(cols)[:6]
    assert mesh.publish_problems(proj, {}) == [
        "silver.orders: port orders.main needs a description on 6 columns (c0, c1, c2, c3, c4)"]


def test_a_reader_of_other_environments_isnt_counted_for_this_one(proj):
    put(proj, "metadata/products/orders.toml",
        'name = "orders"\nstatus = "published"\n[[port]]\nname = "main"\nentity = "silver.orders"\n')
    proj.reload()
    me = mesh.project_name(proj)
    published = [{"id": f"{me}/orders", "consumers": [
        {"consumer_project": "finance", "reads": {"dev": "dev"}},
        {"consumer_project": "sales", "reads": {"prod": "prod"}},
        {"consumer_project": "ops"}]}]
    assert mesh.window_readers(proj, published, "prod") == ["ops", "sales"]
