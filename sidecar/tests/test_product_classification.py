"""A product carries the classification of the data it shares (PB-060 part B): its file declares one,
publishing a port whose data is stricter is refused, and the product floor rule warns about it.
Messages name the table or column and its classification, never a value."""

import pytest

from fabric_desktop import governance_checks as gc
from fabric_desktop.meta import mesh
from fabric_desktop.meta.project import GateError
from fabric_desktop.service import Service

PRODUCT = {"name": "c360", "access": "public", "status": "published", "description": "Customers", "owner": "Chris",
           "ports": [{"name": "customers", "entity": "gold.dim_customer"}]}


@pytest.fixture
def svc(tmp_path):
    s = Service(root=tmp_path / "app")
    s.meta_init(str(tmp_path / "crm"), "3")
    assert [r["status"] for r in s.meta_run()] == ["ok"] * 6
    s.platform_save_domain({"name": "Sales"})
    s.mesh_set_project({"domain": "sales"})
    s.mesh_save_about("gold.dim_customer", {"description": "One row per customer"})
    for c in s.mesh_about("gold.dim_customer")["columns"]:
        s.mesh_save_about("gold.dim_customer", {"description": f"The {c['name']}"}, c["name"])
    return s


def test_the_product_file_keeps_its_classification(svc):
    svc.mesh_save_product(PRODUCT | {"classification": "confidential"})
    [p] = [x for x in svc.mesh_overview()["products"] if x["name"] == "c360"]
    assert p["classification"] == "confidential"
    assert 'classification = "confidential"' in (svc._project().root / "metadata" / "products" / "c360.toml").read_text()


def test_a_classification_that_isnt_one_of_the_four_is_refused(svc):
    with pytest.raises(GateError) as err:
        svc.mesh_save_product(PRODUCT | {"classification": "secret"})
    assert "classification must be one of public, internal, confidential, restricted" in str(err.value.errors)
    assert not (svc._project().root / "metadata" / "products" / "c360.toml").exists()


def test_publishing_data_stricter_than_the_product_says_is_refused(svc):
    svc.mesh_save_product(PRODUCT | {"classification": "internal"})
    svc.mesh_save_about("gold.dim_customer", {"classification": "restricted"}, "email")
    problems = mesh.publish_problems(svc._project(), svc._catalog().call("enrichment", project="crm"))
    assert problems == [("products/c360: port customers shares gold.dim_customer.email, which is Restricted, but the "
                        "product says Internal. Raise the product's classification, or change the column's on its "
                        "entity's About card")]
    with pytest.raises(GateError):
        svc.mesh_publish("dev")
    svc.mesh_save_product(PRODUCT | {"classification": "restricted"})
    assert svc.mesh_publish("dev")["published"] == ["c360"]


def test_a_product_without_a_classification_publishes_unclassified_data_only(svc):
    svc.mesh_save_product(PRODUCT)
    assert svc.mesh_publish("dev")["published"] == ["c360"]
    svc.mesh_save_about("gold.dim_customer", {"classification": "restricted"}, "email")
    with pytest.raises(GateError) as err:
        svc.mesh_publish("dev")
    assert err.value.errors == [("products/c360: port customers shares gold.dim_customer.email, which is "
                                 "Restricted; the product has no classification. Classify the product as "
                                 "Restricted or stricter")]


def test_promote_refuses_a_product_that_shares_data_when_the_catalog_cant_be_read(svc, monkeypatch):
    svc.mesh_save_product(PRODUCT | {"classification": "restricted"})
    assert svc._product_gate(svc._project()) == []

    class Down:
        def call(self, *a, **k):
            raise ConnectionError("catalog down")

    monkeypatch.setattr(svc, "_catalog", lambda: Down())
    problems = svc._product_gate(svc._project())
    assert ("products/c360: couldn't read the catalog's classifications, so the product can't be checked. "
            "Check the catalog is reachable, then try again") in problems
    assert "catalog down" not in repr(problems)
    with pytest.raises(GateError) as err:
        svc.meta_promote("dev", "test")
    assert any("couldn't read the catalog's classifications" in e for e in err.value.errors)


def test_the_strictest_table_or_column_wins():
    cat = {"target": "crm:gold.dim_customer", "classification": "internal",
           "columns": [{"name": "a", "classification": "confidential"}, {"name": "b", "classification": "public"},
                       {"name": "c", "classification": ""}]}
    assert mesh.strictest_classification(cat) == ("confidential", "gold.dim_customer.a")
    cat["classification"] = "restricted"
    assert mesh.strictest_classification(cat) == ("restricted", "gold.dim_customer")
    assert mesh.strictest_classification({"target": "x:y", "classification": "", "columns": []}) == ("", "")


def _settings():
    rule = next(r for r in gc.all_rules() if r["id"] == "classification.product_floor")
    return {rule["id"]: gc.settings_for(rule, "", {})}


def _product(**more):
    return {"kind": "product", "id": "crm/c360", "name": "c360", "project": "crm", "status": "published"} | more


@pytest.mark.parametrize("item,message", [
    (_product(classification="", data_classification="restricted", data_from="gold.dim_customer.email"),
     "Has no classification, but it shares gold.dim_customer.email, which is Restricted."),
    (_product(classification="internal", data_classification="confidential", data_from="gold.dim_customer.email"),
     "Says Internal, but it shares gold.dim_customer.email, which is Confidential."),
])
def test_the_product_floor_rule_names_the_column_and_its_classification(item, message):
    [f] = gc.find_rule("classification.product_floor")[0].check(item, _settings())
    assert f["description"] == message and f["fix"]["action"] == "edit_product"


@pytest.mark.parametrize("item", [
    _product(classification="restricted", data_classification="confidential", data_from="x"),
    _product(classification="confidential", data_classification="confidential", data_from="x"),
    _product(classification="", data_classification="", data_from=""),
])
def test_the_product_floor_rule_passes_when_the_product_is_as_strict(item):
    assert gc.find_rule("classification.product_floor")[0].check(item, _settings()) == []


def test_the_product_floor_rule_skips_drafts_and_unknown_data():
    check = gc.find_rule("classification.product_floor")[0].check
    assert check(_product(status="draft", classification="", data_classification="restricted"), _settings()) is None
    assert check(_product(classification=""), _settings()) is None


def test_a_check_run_gives_products_their_data_classification(svc):
    svc.mesh_save_product(PRODUCT | {"classification": "internal"})
    svc.mesh_save_about("gold.dim_customer", {"classification": "confidential"}, "email")
    saved = svc._catalog().call("enrichment", project="crm")
    [item] = svc._gc_product_items(svc._project(), False, False, saved=saved)
    assert (item["classification"], item["data_classification"], item["data_from"]) == (
        "internal", "confidential", "gold.dim_customer.email")
    [item] = svc._gc_product_items(svc._project(), False, False)
    assert "data_classification" not in item


def test_a_stricter_table_is_named_as_the_table(svc):
    svc.mesh_save_product(PRODUCT | {"classification": "internal"})
    svc.mesh_save_about("gold.dim_customer", {"classification": "restricted"})
    problems = mesh.publish_problems(svc._project(), svc._catalog().call("enrichment", project="crm"))
    assert problems == [("products/c360: port customers shares gold.dim_customer, which is Restricted, but the "
                        "product says Internal. Raise the product's classification, or change the table's on its "
                        "entity's About card")]


def test_the_product_floor_rule_reads_any_case():
    item = _product(classification="Internal", data_classification="Restricted", data_from="gold.dim_customer.email")
    [f] = gc.find_rule("classification.product_floor")[0].check(item, _settings())
    assert f["description"] == "Says Internal, but it shares gold.dim_customer.email, which is Restricted."
    item = _product(classification="RESTRICTED", data_classification="confidential", data_from="x")
    assert gc.find_rule("classification.product_floor")[0].check(item, _settings()) == []
