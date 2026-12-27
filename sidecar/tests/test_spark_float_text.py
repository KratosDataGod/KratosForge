"""A float written as text as Spark writes it (WR-929): Java's Float.toString, the shortest digits that read back as
the same 32-bit float, and at least two. DuckDB wrote a float's exact digits (15000000512.0 for 1.5E10, 1288716.25
for 1288716.2) and one digit for the smallest (1.0E-45 for 1.4E-45). Doubles keep DuckDB's shortest digits, which are
Java's. Checked through CAST to STRING, concat and format_string, in a notebook and
in Databricks SQL. Expected text is Spark 3.5.3's (4.0.1 gives the same); the values are fixed ones plus seeded
random floats (seed 926)."""
import pytest

from fabric_desktop.engines import local_sql
from fabric_desktop.engines.contract import SessionConfig


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))


@pytest.fixture(scope="module")
def spark():
    from fabric_desktop.notebook import Kernel
    return Kernel().namespace["spark"]


@pytest.fixture(scope="module")
def session():
    s = local_sql.DuckDBSession(SessionConfig("float-text"))
    yield s
    s.close()


# (the float literal, Spark's text of CAST(literal AS FLOAT))
FLOATS = [
    ('1.5e10', '1.5E10'),
    ('1e7', '1.0E7'),
    ('1.0e8', '1.0E8'),
    ('3.4028235e38', '3.4028235E38'),
    ('1.17549435e-38', '1.1754944E-38'),
    ('1.4e-45', '1.4E-45'),
    ('123456789', '1.2345679E8'),
    ('16777217', '1.6777216E7'),
    ('0.001', '0.001'),
    ('9999999', '9999999.0'),
    ('-2.5e12', '-2.5E12'),
    ('1e20', '1.0E20'),
    ('7.0e-4', '7.0E-4'),
    ('33554432', '3.3554432E7'),
    ('1.2e15', '1.2E15'),
    ('-9.876543e9', '-9.876543E9'),
    ('8.68277e13', '8.68277E13'),
    ('8.37122e7', '8.37122E7'),
    ('6.5697e-17', '6.5697E-17'),
    ('8.01654e26', '8.01654E26'),
    ('6.41675e-38', '6.41675E-38'),
    ('7.05527e0', '7.05527'),
    ('2.00206e-9', '2.00206E-9'),
    ('9.41163e-1', '0.941163'),
    ('7.6922e-23', '7.6922E-23'),
    ('9.4235e-16', '9.4235E-16'),
    ('7.91324e24', '7.91324E24'),
    ('5.37805e-2', '0.0537805'),
    ('8.93283e34', '8.93283E34'),
    ('8.37827e3', '8378.27'),
    ('7.38153e-34', '7.38153E-34'),
    ('5.21627e-21', '5.21627E-21'),
    ('1.49998e20', '1.49998E20'),
    ('2.27788e31', '2.27788E31'),
    ('5.44314e-7', '5.44314E-7'),
    ('9.59096e19', '9.59096E19'),
    ('4.9546e26', '4.9546E26'),
    ('1.43379e18', '1.43379E18'),
    ('2.31705e30', '2.31705E30'),
    ('3.50908e4', '35090.8'),
    ('2.10851e0', '2.10851'),
    ('3.58655e6', '3586550.0'),
    ('5.54324e-11', '5.54324E-11'),
    ('3.38228e10', '3.38228E10'),
    ('4.53854e16', '4.53854E16'),
    ('4.51203e-22', '4.51203E-22'),
    ('3.1818e-34', '3.1818E-34'),
    ('3.32044e29', '3.32044E29'),
    ('3.65113e11', '3.65113E11'),
    ('9.69929e-20', '9.69929E-20'),
    ('6.0983e-30', '6.0983E-30'),
    ('8.58216e-25', '8.58216E-25'),
    ('2.18642e-3', '0.00218642'),
    ('2.18823e33', '2.18823E33'),
    ('6.80651e-14', '6.80651E-14'),
    ('-8.386885155090918e+31', '-8.386885E31'),
    ('355767484416.0', '3.557675E11'),
    ('1.0841970527555976e+27', '1.08419705E27'),
    ('9.952865062993078e-28', '9.952865E-28'),
    ('7.417028188124836e+20', '7.417028E20'),
    ('5.023539824747829e-18', '5.02354E-18'),
    ('2.7828964010152807e-19', '2.7828964E-19'),
    ('1321.6334228515625', '1321.6334'),
    ('8.039999337814347e+19', '8.039999E19'),
    ('2.2911624066419322e-23', '2.2911624E-23'),
    ('-3.254430006277254e+21', '-3.25443E21'),
    ('-2.771692675510084e-30', '-2.7716927E-30'),
    ('-28566.056640625', '-28566.057'),
    ('-8.125405990732417e-27', '-8.125406E-27'),
    ('1288716.25', '1288716.2'),
    ('-2.9071296629378408e+35', '-2.9071297E35'),
    ('-8.336623481342049e-21', '-8.3366235E-21'),
    ('6.290458679199219', '6.2904587'),
    ('7.355560930309701e-13', '7.355561E-13'),
    ('-2.1499489729717993e+20', '-2.149949E20'),
]

FORMS = {
    "cast": "CAST(CAST({v} AS FLOAT) AS STRING)",
    "concat": "concat('', CAST({v} AS FLOAT))",
    "format_string": "format_string('%s', CAST({v} AS FLOAT))",
}


def _select(forms, values):
    return "SELECT " + ", ".join(f"{form.format(v=v)} AS c{i}_{j}" for i, v in enumerate(values)
                                 for j, form in enumerate(forms))


@pytest.mark.parametrize("form", list(FORMS))
def test_float_text_in_a_notebook(spark, form):
    got = list(spark.sql(_select([FORMS[form]], [v for v, _ in FLOATS])).collect()[0])
    assert dict(zip([v for v, _ in FLOATS], got, strict=True)) == dict(FLOATS)


@pytest.mark.parametrize("form", list(FORMS))
def test_float_text_in_databricks_sql(session, form):
    sql = session._sql(_select([FORMS[form]], [v for v, _ in FLOATS]), "databricks")
    got = list(session._con.sql(sql).fetchall()[0])
    assert dict(zip([v for v, _ in FLOATS], got, strict=True)) == dict(FLOATS)


# (a double literal, Spark's text of it)
DOUBLES = [("1e23D", "1.0E23"), ("1.5e10D", "1.5E10"), ("1e-5D", "1.0E-5"), ("1288716.25D", "1288716.25"),
           ("2.2250738585072014E-308D", "2.2250738585072014E-308"), ("0.1D", "0.1"), ("-3.0E-4D", "-3.0E-4")]


def test_double_text_is_unchanged(spark, session):
    sql = "SELECT " + ", ".join(f"CAST({v} AS STRING)" for v, _ in DOUBLES)
    want = [w for _, w in DOUBLES]
    assert list(spark.sql(sql).collect()[0]) == want
    assert list(session._con.sql(session._sql(sql, "databricks")).fetchall()[0]) == want


def test_a_float_column_in_the_dataframe_api(spark):
    df = spark.sql("SELECT CAST(v AS FLOAT) AS f FROM VALUES (1.5e10), (1288716.25), (0.1), (NULL) AS t(v)")
    assert [r[0] for r in df.selectExpr("CAST(f AS STRING)").collect()] == ["1.5E10", "1288716.2", "0.1", None]
    assert [r[0] for r in df.select(df.f.cast("string")).collect()] == ["1.5E10", "1288716.2", "0.1", None]
