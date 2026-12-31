"""PF-05 (persona audit 12-27): Update model (meta_build_model with replace=True) keeps what a Power BI developer
added to the semantic model in Fabric. KratosForge regenerates its own tables and columns; a measure it didn't
generate, read back from Fabric's definition, is carried into the replacement instead of dropped.

Fails on main 5f1caa06 (the measure is dropped; meta.js's confirm says such objects "are lost"). Adopt with the fix.
"""
import base64

import pytest

from tests.test_cloud import FolderOneLake, svc  # noqa: F401 - svc is a fixture

USER_MEASURE = "\tmeasure 'Net margin %' = DIVIDE([fact_sales total net_amount], 100)\n\t\tformatString: 0.0%\n"
FACT = "definition/tables/fact_sales.tmdl"


def _test_env_on_onelake(svc, tmp_path, monkeypatch):
    project = svc._project()
    store = FolderOneLake(tmp_path / "onelake", "test", [layer.lakehouse for layer in project.layers] + ["LH_Meta"])
    for e in project.entities.values():
        lh = project.layer(e.layer).lakehouse
        store.write(lh, e.schema, e.table, svc._store(project, "dev").read(lh, e.schema, e.table))
    monkeypatch.setattr(svc, "_store", lambda p, env, create=False: store if env == "test" else type(svc)._store(svc, p, env, create))


def _fabric_returns(svc, parts):
    svc.fake.get_item_definition = lambda ws, item_id, fmt=None: {"definition": {"parts": [
        {"path": p, "payload": base64.b64encode(t.encode()).decode(), "payloadType": "InlineBase64"} for p, t in parts.items()]}}


def _models(svc):
    return [c[2] for c in svc.fake.calls if c[0] == "model"]


def test_update_model_keeps_a_measure_added_in_fabric(svc, tmp_path, monkeypatch):
    _test_env_on_onelake(svc, tmp_path, monkeypatch)
    svc.meta_build_model("test")
    first = _models(svc)[0]
    _fabric_returns(svc, {**first, FACT: first[FACT] + USER_MEASURE})

    svc.meta_build_model("test", replace=True)
    written = _models(svc)[-1]
    assert "measure 'Net margin %'" in written[FACT], "the measure added in Fabric was dropped"
    assert written[FACT].count("measure 'Net margin %'") == 1, "carried once, not doubled"
    assert "formatString: 0.0%" in written[FACT]
    # What KratosForge generates is still its own: every generated part is written again.
    assert set(first) <= set(written)


def test_update_model_with_nothing_added_in_fabric_writes_what_it_generates(svc, tmp_path, monkeypatch):
    _test_env_on_onelake(svc, tmp_path, monkeypatch)
    svc.meta_build_model("test")
    first = _models(svc)[0]
    _fabric_returns(svc, first)
    svc.meta_build_model("test", replace=True)
    assert _models(svc)[-1][FACT] == first[FACT]


def test_update_model_writes_nothing_when_something_added_in_fabric_would_be_lost(svc, tmp_path, monkeypatch):
    _test_env_on_onelake(svc, tmp_path, monkeypatch)
    svc.meta_build_model("test")
    first = _models(svc)[0]
    _fabric_returns(svc, {**first, FACT: first[FACT] + "\tmeasure 'fact_sales rows' = 1\n"
                                                      "\t\tlineageTag: 8f2c1d7e-3a4b-4c5d-9e6f-0a1b2c3d4e5f\n"})
    with pytest.raises(RuntimeError, match=r"wasn't updated: .*measure 'fact_sales rows' in 'fact_sales' "
                                           r"\(KratosForge now makes one with that name\)"):
        svc.meta_build_model("test", replace=True)
    assert len(_models(svc)) == 1, "nothing was written"


def test_the_reply_names_what_was_kept_from_fabric(svc, tmp_path, monkeypatch):
    _test_env_on_onelake(svc, tmp_path, monkeypatch)
    svc.meta_build_model("test")
    first = _models(svc)[0]
    _fabric_returns(svc, {**first, FACT: first[FACT] + USER_MEASURE})
    assert svc.meta_build_model("test", replace=True)["kept_from_fabric"] == ["measure 'Net margin %' in 'fact_sales'"]
