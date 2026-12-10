"""ACP-07 WR-759: practice datasets on this PC (academy/datasetstore.py) and their engine calls. Inputs are
type-checked before DuckDB opens; one practice database with a schema per industry; manifests read back are checked
field by field; exercises' own data is never touched."""

from __future__ import annotations

import json

import duckdb
import pytest

from fabric_desktop import audit, server
from fabric_desktop.academy import datagen, datasetstore
from fabric_desktop.academy_service import METHODS, AcademyMixin


class _Svc(AcademyMixin):
    def __init__(self, root):
        self.root = root


@pytest.fixture
def svc(tmp_path):
    return _Svc(tmp_path)


def test_methods_are_served_reads_unaudited_make_audited():
    assert {"academy_datasets", "academy_dataset_make"} <= METHODS <= server.METHODS
    assert not audit.audited("academy_datasets") and audit.audited("academy_dataset_make")


def test_industries_name_their_things_in_us_spelling():
    by = {i["id"]: i for i in datasetstore.industries()}
    assert len(by) == 10 and by["retail"]["plural"] == {"party": "customers", "item": "products", "transaction": "sales"}
    assert by["education"]["transaction"] == "enrollment" and by["education"]["plural"]["transaction"] == "enrollments"
    assert by["professional_services"]["plural"]["transaction"] == "timesheet entries"
    assert by["financial_services"]["name"] == "Financial services"


def test_nothing_made_reads_as_empty_and_writes_nothing(svc, tmp_path):
    out = svc.academy_datasets()
    assert out["made"] == [] and out["scales"] == {"S": 1000, "M": 100000, "L": 2000000}
    assert out["database"].endswith("practice.duckdb") and not (tmp_path / "academy").exists()


def test_make_keeps_the_manifest_and_the_tables(svc, tmp_path):
    out = svc.academy_dataset_make("retail", "S", 7)
    m = out["manifest"]
    assert m["tables"] == {"fx_rates": 1460, "parties": 64, "items": 20, "transactions": 1010}
    assert [p["kind"] for p in m["problems"]] == list(datagen.PROBLEMS)
    assert {p["kind"]: p["rows"] for p in m["problems"]}["duplicates"] == 10
    con = duckdb.connect(out["database"], read_only=True)
    try:
        assert con.execute("SELECT count(*) FROM retail.transactions").fetchone()[0] == 1010
    finally:
        con.close()
    svc.academy_dataset_make("healthcare", 200, 3)
    made = svc.academy_datasets()["made"]
    assert [x["industry"] for x in made] == ["retail", "healthcare"] and made[1]["scale"] == 200
    again = svc.academy_dataset_make("retail", "S", 8)["manifest"]
    assert again["seed"] == 8 and len(svc.academy_datasets()["made"]) == 2


@pytest.mark.parametrize(("kwargs", "words"), [
    ({"industry": "Retail"}, "industry"), ({"industry": ["retail"]}, "industry"), ({"industry": "retail; DROP"}, "industry"),
    ({"industry": "retail", "scale": "XL"}, "scale"), ({"industry": "retail", "scale": 99}, "scale"),
    ({"industry": "retail", "scale": True}, "scale"), ({"industry": "retail", "scale": 10**9}, "scale"),
    ({"industry": "retail", "scale": 2.5}, "scale"), ({"industry": "retail", "seed": -1}, "seed"),
    ({"industry": "retail", "seed": "7"}, "seed"), ({"industry": "retail", "seed": 2**31}, "seed"),
])
def test_bad_input_is_refused_before_anything_is_made(svc, tmp_path, kwargs, words):
    with pytest.raises(ValueError, match=words):
        svc.academy_dataset_make(**kwargs)
    assert not (tmp_path / "academy").exists()


@pytest.mark.parametrize("damage", [
    lambda d: d.update(industry="healthcare"), lambda d: d.update(tables=[]), lambda d: d["tables"].pop("items"),
    lambda d: d["tables"].update(items=-1), lambda d: d["tables"].update(items=True), lambda d: d.update(problems=[]),
    lambda d: d["problems"].reverse(), lambda d: d["problems"][0].update(rows="5"),
    lambda d: d["problems"][0].update(how_to_find="x" * 301), lambda d: d.update(seed=-3), lambda d: d.update(scale="XL"),
])
def test_a_manifest_that_doesnt_pass_is_left_out(svc, tmp_path, damage):
    svc.academy_dataset_make("retail", "S", 7)
    p = datasetstore.folder(tmp_path) / "retail.json"
    doc = json.loads(p.read_text(encoding="utf-8"))
    damage(doc)
    p.write_text(json.dumps(doc), encoding="utf-8")
    assert svc.academy_datasets()["made"] == []


def test_a_manifest_file_for_an_unknown_industry_is_ignored(svc, tmp_path):
    svc.academy_dataset_make("retail", "S", 7)
    (datasetstore.folder(tmp_path) / "space.json").write_text("{}", encoding="utf-8")
    assert [m["industry"] for m in svc.academy_datasets()["made"]] == ["retail"]


def test_a_database_held_open_elsewhere_says_so(svc, tmp_path, monkeypatch):
    def held(*a, **k):
        raise duckdb.IOException("Could not set lock on file")

    monkeypatch.setattr(datasetstore.duckdb, "connect", held)
    with pytest.raises(ValueError, match="open somewhere else"):
        svc.academy_dataset_make("retail", "S", 7)
