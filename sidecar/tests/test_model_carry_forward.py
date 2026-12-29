"""Updating a Direct Lake model keeps what someone added to it in Fabric (semantic.carry_forward), or writes
nothing and names what would be lost (semantic.WouldDrop)."""
import pytest

from fabric_desktop import semantic, tmdl

PBI_TAG = "8f2c1d7e-3a4b-4c5d-9e6f-0a1b2c3d4e5f"  # a random (version 4) tag, as Power BI gives added objects


def _tables():
    dim = semantic.ModelTable("dim_customer", "gold.dim_customer", "gold", "dim_customer",
                              [("customer_sk", "long"), ("name", "string")], surrogate_key="customer_sk", is_dimension=True)
    fact = semantic.ModelTable("fact_sales", "gold.fact_sales", "gold", "fact_sales",
                               [("customer_sk", "long"), ("amount", "double")])
    return [dim, fact], [semantic.Relationship("fact_sales", "customer_sk", "dim_customer", "customer_sk")]


def _built(tables=None, rels=None):
    t, r = _tables()
    return semantic.build(tables if tables is not None else t, rels if rels is not None else r, "srv", "ep")


def _edit(parts, path, extra):
    return {**parts, path: parts[path] + extra}


FACT = "definition/tables/fact_sales.tmdl"
MEASURE = f"\tmeasure 'Net margin' = [fact_sales total amount] / 2\n\t\tlineageTag: {PBI_TAG}\n"


def test_the_tags_this_app_makes_are_told_from_ones_power_bi_gives():
    assert semantic.ours(semantic.tag("measure", "gold.x"))
    assert not semantic.ours(PBI_TAG)
    assert not semantic.ours(None) and not semantic.ours("not a guid") and not semantic.ours(3)


def test_measures_tables_relationships_and_roles_added_in_fabric_are_kept():
    first = _built()
    existing = _edit(first, FACT, MEASURE + "\tcolumn Double = [amount] * 2\n\t\ttype: calculated\n"
                                  f"\t\tlineageTag: {PBI_TAG}\n")
    existing["definition/tables/Targets.tmdl"] = (f"table Targets\n\tlineageTag: {PBI_TAG}\n"
                                                  "\tcolumn customer_sk\n\t\tdataType: int64\n\t\tsourceColumn: customer_sk\n"
                                                  "\tpartition Targets = calculated\n\t\tsource = DATATABLE(\"customer_sk\", INTEGER, {{1}})\n")
    existing["definition/relationships.tmdl"] += ("relationship 0c1d2e3f-4a5b-4c6d-8e7f-9a0b1c2d3e4f\n"
                                                  "\tfromColumn: Targets.customer_sk\n\ttoColumn: dim_customer.customer_sk\n")
    existing["definition/roles/Readers.tmdl"] = "role Readers\n\tmodelPermission: read\n"
    kept: list[str] = []
    t, r = _tables()
    parts = semantic.build(t, r, "srv", "ep", existing=existing, kept=kept)
    assert kept == ["measure 'Net margin' in 'fact_sales'", "column 'Double' in 'fact_sales'", "table 'Targets'",
                    "relationship Targets.customer_sk to dim_customer.customer_sk", "role 'Readers'"]
    bim, report = tmdl.to_bim(parts)
    assert report == []
    old, _ = tmdl.to_bim(existing)
    assert tmdl.differences(old, bim) == []  # nothing changed upstream, so the update writes the model it read
    # Generated parts are still what the metadata makes.
    assert all(parts[p] == first[p] for p in first if p not in (FACT, "definition/relationships.tmdl", "definition/model.tmdl"))


def test_a_generated_measure_whose_column_is_gone_goes_away_but_one_added_in_fabric_stays():
    existing = _edit(_built(), FACT, MEASURE)
    t, r = _tables()
    t[1].columns = [("customer_sk", "long")]  # amount dropped upstream: its total measure goes with it
    parts = semantic.build(t, r, "srv", "ep", existing=existing, kept=[])
    assert "measure 'fact_sales total amount'" not in parts[FACT] and "measure 'Net margin'" in parts[FACT]


@pytest.mark.parametrize("extra,why", [
    (MEASURE.replace("'Net margin'", "'fact_sales rows'"), "KratosForge now makes one with that name"),
    (f"\tcolumn extra\n\t\tdataType: string\n\t\tsourceColumn: extra\n\t\tlineageTag: {PBI_TAG}\n",
     "it reads a lakehouse column this model doesn't have"),
    (f"\thierarchy H\n\t\tlineageTag: {PBI_TAG}\n\t\tlevel L\n\t\t\tcolumn: gone\n", "one of its columns is gone"),
], ids=["name", "datacol", "hier"])
def test_what_can_t_be_kept_is_named_and_nothing_is_built(extra, why):
    t, r = _tables()
    with pytest.raises(semantic.WouldDrop) as e:
        semantic.build(t, r, "srv", "ep", existing=_edit(_built(), FACT, extra))
    assert len(e.value.objects) == 1 and e.value.objects[0].endswith(f"in 'fact_sales' ({why})")


def test_a_measure_in_a_table_this_update_leaves_out_is_named():
    existing = _edit(_built(), FACT, MEASURE)
    dim, _ = _tables()[0]
    with pytest.raises(semantic.WouldDrop) as e:
        semantic.build([dim], [], "srv", "ep", existing=existing, entities=["gold.dim_customer", "gold.fact_sales"])
    assert e.value.objects == ["measure 'Net margin' in 'fact_sales' (this update leaves 'fact_sales' out)"]


def test_a_relationship_and_a_role_whose_table_is_gone_are_named():
    existing = _built()
    existing["definition/relationships.tmdl"] += ("relationship 0c1d2e3f-4a5b-4c6d-8e7f-9a0b1c2d3e4f\n"
                                                  "\tfromColumn: fact_sales.customer_sk\n\ttoColumn: Gone.customer_sk\n")
    existing["definition/roles/R.tmdl"] = "role R\n\tmodelPermission: read\n\ttablePermission Gone = TRUE()\n"
    t, r = _tables()
    with pytest.raises(semantic.WouldDrop) as e:
        semantic.build(t, r, "srv", "ep", existing=existing)
    assert e.value.objects == ["relationship fact_sales.customer_sk to Gone.customer_sk (one of its columns is gone)",
                               "role 'R' (a table it names is gone)"]


def test_what_the_tmdl_reader_can_t_read_blocks_the_update_instead_of_vanishing():
    existing = {**_built(), "definition/functions.tmdl": "function Twice = (x) => x * 2\n"}
    t, r = _tables()
    with pytest.raises(semantic.WouldDrop) as e:
        semantic.build(t, r, "srv", "ep", existing=existing)
    assert e.value.objects and all(o.endswith("(KratosForge can't read it yet)") for o in e.value.objects)


def test_with_nothing_added_the_update_is_exactly_what_is_generated():
    first = _built()
    t, r = _tables()
    kept: list[str] = []
    assert semantic.build(t, r, "srv", "ep", existing=first, kept=kept) == first
    assert kept == []


V5_OTHER = "c0a8e3b1-1f2d-5a3b-8c4d-5e6f7a8b9c0d"  # name-based, as some tools write, but not one this app makes


def test_a_name_based_tag_this_app_doesn_t_make_is_not_taken_for_its_own():
    existing = _edit(_built(), FACT, MEASURE.replace(PBI_TAG, V5_OTHER))
    kept: list[str] = []
    t, r = _tables()
    assert "measure 'Net margin'" in semantic.build(t, r, "srv", "ep", existing=existing, kept=kept)[FACT]
    assert kept == ["measure 'Net margin' in 'fact_sales'"]


def test_a_table_with_a_name_based_tag_this_project_doesn_t_make_is_named_not_dropped():
    existing = {**_built(), "definition/tables/Old.tmdl": (f"table Old\n\tlineageTag: {semantic.tag('table', 'gold.old')}\n"
                                                           "\tcolumn a\n\t\tdataType: int64\n\t\tsourceColumn: a\n")}
    t, r = _tables()
    with pytest.raises(semantic.WouldDrop) as e:
        semantic.build(t, r, "srv", "ep", existing=existing)
    assert e.value.objects == [("table 'Old' (KratosForge doesn't make it from this project, so delete it in Fabric if it "
                                "isn't used)")]


def test_a_role_that_wouldn_t_be_written_as_read_is_refused(monkeypatch):
    existing = {**_built(), "definition/roles/R.tmdl": "role R\n\tmodelPermission: read\n"
                                                        "\ttablePermission fact_sales = [amount] > 0\n"}
    real = tmdl.from_bim

    def weaker(bim):  # a writer that loses a role's filter without saying so
        for role in bim["model"].get("roles") or []:
            for p in role.get("tablePermissions") or []:
                p.pop("filterExpression", None)
        return real(bim)
    monkeypatch.setattr(semantic.tmdl, "from_bim", weaker)
    t, r = _tables()
    with pytest.raises(semantic.WouldDrop) as e:
        semantic.build(t, r, "srv", "ep", existing=existing)
    assert e.value.objects == ["role 'R' (KratosForge can't write its permissions back exactly as they are)"]
    monkeypatch.setattr(semantic.tmdl, "from_bim", real)
    kept: list[str] = []
    assert "tablePermission fact_sales = [amount] > 0" in semantic.build(
        t, r, "srv", "ep", existing=existing, kept=kept)["definition/roles/R.tmdl"]
    assert kept == ["role 'R'"]


def test_a_relationship_another_tool_named_with_a_name_based_uuid_is_kept():
    existing = _built()
    existing["definition/relationships.tmdl"] += (f"relationship {V5_OTHER}\n"
                                                  "\tfromColumn: fact_sales.amount\n\ttoColumn: dim_customer.customer_sk\n"
                                                  "\tisActive: false\n")
    kept: list[str] = []
    t, r = _tables()
    parts = semantic.build(t, r, "srv", "ep", existing=existing, kept=kept)
    assert f"relationship {V5_OTHER}" in parts["definition/relationships.tmdl"]
    assert kept == ["relationship fact_sales.amount to dim_customer.customer_sk"]


@pytest.mark.parametrize("collection,kind", [("roles", "role"), ("perspectives", "perspective"),
                                             ("cultures", "culture"), ("expressions", "expression")],
                         ids=["role", "persp", "culture", "expr"])
def test_an_object_added_in_fabric_whose_name_is_taken_is_named(collection, kind):
    t, r = _tables()
    bim = semantic.model_bim(t, r, "srv", "ep")
    obj = {"name": "Same", "kind": "m", "expression": "1"} if kind == "expression" else {"name": "Same"}
    bim["model"].setdefault(collection, []).append(dict(obj))  # as if this app now made one by that name
    old = {"compatibilityLevel": 1604, "model": {collection: [obj]}}
    files, report = tmdl.from_bim(old)
    assert report == []
    kept, drop = semantic.carry_forward(bim, files, [x.entity for x in t])
    assert kept == [] and drop == [f"{kind} 'Same' (its name is taken)"]
