"""Fuzz readers of warehouse project files (warehouse_project_service), saved proofs and Fabric run logs
(prove_service), notebookutils credentials replies and tokens (notebookutils_local), and the model
definitions semantic parity compares (semantic_parity).

Each case is a seeded mutation of a valid example (tests/settings_fuzz.py): cut short, wrong types, deep
nesting, huge numbers, NaN, NUL, a BOM, duplicate keys, Windows device names and over-long names. Every
case is read, or refused with a named error and a plain message, and never raises anything else."""

from __future__ import annotations

import base64
import json
import logging
import random
import shutil
import time
from pathlib import Path

import pytest
import requests

from fabric_desktop import known_folders, notebookutils_local as nu, prove_service, semantic_parity as sp
from fabric_desktop import warehouse_project_service as wp
from fabric_desktop.prove_service import ProveMixin
from fabric_desktop.proof_runtime import PROOF_ROOT

from tests.settings_fuzz import ODD_VALUES, deep_mutations, mutations
from tests.cpu_time import gc_paused

TABLE = "CREATE TABLE [dbo].[DimCustomer]\n(\n    [CustomerKey] int NOT NULL\n);\nGO\n"
VIEW = "CREATE VIEW [dbo].[vw_Sales] AS SELECT 1 AS x;\nGO\n"
ODD_NAMES = ["nul", "con", "CON.sql", "a/b", "..", "x" * 300, "\x00", "é", "\u202e"]


# ---- warehouse project files

def test_a_file_of_many_unclosed_comments_or_names_is_read_in_linear_time():
    """An unclosed /* or [ was searched to the end of the file from each one, so a 1 MB file of them took
    many minutes to list."""
    for unit in ("/* ", "CREATE TABLE [", "create table x.[", 'CREATE VIEW "'):
        with gc_paused():
            started = time.thread_time()
            wp.defines(unit * (200_000 // len(unit)))
            assert time.thread_time() - started < 3, unit


def test_an_unclosed_comment_hides_the_rest_and_a_name_over_128_characters_isnt_one():
    assert wp.defines("CREATE VIEW v AS SELECT 1 /* open") == {"kind": "view", "schema": "dbo", "name": "v"}
    assert wp.defines("/* open CREATE TABLE t") is None
    assert wp.defines("CREATE TABLE [" + "a" * 128 + "]")["name"] == "a" * 128
    assert wp.defines("CREATE TABLE [" + "a" * 129 + "]") is None


@pytest.fixture
def svc(tmp_path, monkeypatch):
    if not shutil.which("git"):
        pytest.skip("git is not installed")
    from fabric_desktop.service import Service
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    s = Service(client_id="x", root=tmp_path / "app")
    repo = tmp_path / "repo"
    repo.mkdir()
    s.git_init(str(repo))
    s.fuzz_repo = repo
    return s


@pytest.mark.parametrize("bad", [[1], ["table"], [None], [{"kind": "table", "schema": "dbo", "name": 5, "text": TABLE}],
                                 [{"kind": "table", "schema": "dbo", "name": "t", "text": {"a": 1}}],
                                 [{"kind": ["table"], "schema": "dbo", "name": "t", "text": TABLE}]])
def test_objects_that_arent_kind_schema_name_and_text_are_refused_by_name(svc, bad):
    """A list entry that isn't a dict raised AttributeError; a number or a dict was written as a name or script."""
    (svc.fuzz_repo / "W.Warehouse").mkdir()
    repo = str(svc.fuzz_repo)
    with pytest.raises(ValueError, match=r"^Nothing was written, because an object sent isn't"):
        svc.wh_project_write(repo, bad, "W.Warehouse")
    with pytest.raises(ValueError, match=r"^Nothing was compared, because an object sent isn't"):
        svc.wh_project_compare(repo, "W.Warehouse", bad)
    assert not any((svc.fuzz_repo / "W.Warehouse").rglob("*.sql"))


_BODIES = [b"", b"\xef\xbb\xbf" + TABLE.encode(), b"\xff\xfe" + TABLE.encode("utf-16-le"), TABLE.encode()[:20],
           b"\x00" * 50, TABLE.encode().replace(b"Dim", b"\xff"), b"CREATE TABLE [" + b"a" * 5000, b"CREATE TABLE [nul]",
           b"CREATE SCHEMA [con]", b"CREATE TABLE [a/b].[c]", b"CREATE VIEW " + b"[x]]" * 1000, b"/* " * 2000,
           b'CREATE TABLE "\x00".t', TABLE.encode() * 2, VIEW.encode()]
_PLATFORMS = [b"", b"[]", b"null", b'{"metadata": []}', b'{"metadata": {"displayName": 5}}', b"\xff",
              b'{"metadata": {"displayName": "\\u0000"}}', b"[" * 100_000, b'{"metadata": {"displayName": "a"}, "metadata": 1}']


def test_mutated_project_files_and_objects_are_read_or_refused_by_name(svc):
    repo, project = svc.fuzz_repo, svc.fuzz_repo / "W.Warehouse"
    for seed in range(25):
        rnd = random.Random(seed)
        shutil.rmtree(project, ignore_errors=True)
        (project / "dbo" / "Tables").mkdir(parents=True)
        (project / ".platform").write_bytes(rnd.choice(_PLATFORMS))
        for i in range(rnd.randint(0, 4)):
            body = bytearray(rnd.choice(_BODIES))
            for _ in range(rnd.randint(0, 2)):
                if body:
                    body[rnd.randrange(len(body))] = rnd.randrange(256)
            (project / "dbo" / "Tables" / f"{i}{rnd.choice(['a.sql', 'nul.sql', 'x' * 120 + '.sql', 'é.sql'])}").write_bytes(body)
        objects = []
        for i in range(rnd.randint(0, 5)):
            o = {"kind": rnd.choice(["table", "view", "schema", "procedure"]), "schema": "dbo", "name": f"T{i}", "text": TABLE}
            if rnd.random() < 0.5:
                o[rnd.choice(list(o))] = rnd.choice(ODD_NAMES + ["", None])
            objects.append(o)
        listed = svc.wh_projects_list()["projects"]
        assert [p["folder"] for p in listed] == ["W.Warehouse"] and isinstance(listed[0]["name"], str), seed
        for f in svc.wh_project_files(str(repo), "W.Warehouse")["files"]:
            assert f.get("problem") or f["kind"] in wp.KINDS, (seed, f)
        svc.wh_project_compare(str(repo), "W.Warehouse", objects)
        svc.wh_project_write(str(repo), objects, "W.Warehouse", dry_run=True)
        out = svc.wh_project_write(str(repo), objects, "W.Warehouse", replace=True)
        assert sum(out["counts"].values()) == len(objects), seed
        for path in ("nul.sql", "a/../b.sql", "x" * 300 + ".sql", "/etc/passwd.sql", "con/a.sql"):
            with pytest.raises(ValueError):
                svc.wh_project_read(str(repo), "W.Warehouse", path)
    assert sorted(p.name for p in repo.iterdir()) == [".git", "W.Warehouse"]  # nothing written beside the project


# ---- notebookutils credentials

def _token(payload: bytes) -> str:
    # pragma: allowlist secret (made up): header and signature are placeholders, the body is built here
    return "h." + base64.urlsafe_b64encode(payload).decode().rstrip("=") + ".s"


@pytest.mark.parametrize("payload", [b'{"exp": ' + b"9" * 400 + b"}", b"[" * 100_000 + b"]" * 100_000,
                                     b'{"exp": 1e999}', b'{"exp": Infinity}', b'{"exp": "99999999999"}',
                                     b'{"exp": NaN}', b'{"exp": true}'])
def test_a_token_whose_expiry_isnt_a_finite_number_isnt_valid(payload):
    """A huge expiry raised OverflowError and deep nesting RecursionError; an infinite or text one was valid."""
    creds = nu.build(nu.Host(token=lambda aud: "t")).credentials
    assert creds.isValidToken(_token(payload)) is False


def test_mutated_token_claims_are_valid_or_not_and_never_raise():
    creds = nu.build(nu.Host(token=lambda aud: "t")).credentials
    claims = {"exp": time.time() + 3600, "aud": "https://storage.azure.com", "oid": "x", "scp": "user_impersonation"}
    assert creds.isValidToken(_token(json.dumps(claims).encode())) is True
    for label, body in [*mutations(claims, 3, 80), *deep_mutations(claims, 4, 40)]:
        assert creds.isValidToken(_token(body)) in (True, False), label
        assert creds.isValidToken(_token(body).replace(".", "\x00", 1)) is False, label


class _Reply:
    def __init__(self, status: int, content: bytes):
        self.status_code, self.content, self.headers = status, content, {}

    def json(self):
        return json.loads(self.content)


def test_a_key_vault_reply_that_isnt_a_secret_is_refused_by_name(monkeypatch):
    """resp.json()["value"] raised KeyError, TypeError or JSONDecodeError, or gave back a number or a list."""
    creds = nu.build(nu.Host(token=lambda aud: "t")).credentials
    secret = "made-up-" + "x" * 8  # pragma: allowlist secret (made up)
    good = {"value": secret, "id": "https://kv1.vault.azure.net/secrets/pw/1", "attributes": {"enabled": True}}
    cases = [("good", json.dumps(good).encode()), *mutations(good, 5, 60), *deep_mutations(good, 6, 40)]
    for label, body in cases:
        for status in (200, 400, 404, 429, 500):
            reply = _Reply(status, body)
            monkeypatch.setattr(nu, "send_with_retry", lambda send, method, reply=reply: reply)
            try:
                got = creds.getSecret("kv1", "pw")
            except requests.HTTPError as exc:
                assert status >= 400 and "Key Vault https://kv1.vault.azure.net" in str(exc), label
                continue
            except ValueError as exc:
                assert status < 400 and "didn't send a usable value" in str(exc), label
                continue
            assert status < 400 and isinstance(got, str), label
            if label == "good":
                assert got == secret


# ---- saved proofs and Fabric run logs

class _Bare(ProveMixin):
    def __init__(self, root: Path):
        self.root = root
        self.deleted: list[tuple] = []

    def _proof_state(self):
        return {}

    def _proof_delete_folder(self, ref, rel):
        self.deleted.append((ref, rel))

    def _proof_location(self, ref):
        return "/nowhere", dict


@pytest.fixture
def bare(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(known_folders, "downloads", lambda: tmp_path / "Downloads")
    b = _Bare(tmp_path / "app")
    b.root.mkdir(parents=True)
    return b


PROOF = {"id": "20260101-000000-abcdef", "name": "nb", "state": "done", "started_at": "2026-01-01", "finished_at": None,
         "lakehouse": {"name": "lh", "workspace_id": "w", "lakehouse_id": "l", "workspace_name": "ws"},
         "pc": {"status": "ok"}, "fabric": {"status": "ok"},
         "tables": [{"table": "dbo.t", "pc_written": True, "fabric_written": False}], "inputs": {}}


@pytest.mark.parametrize("change", [{"state": None}, {"lakehouse": None}, {"lakehouse": {"workspace_id": 5}},
                                    {"tables": [1]}, {"pc": []}, {"id": ""}, {"name": 5}])
def test_a_damaged_saved_proof_is_refused_by_name_before_anything_is_deleted(bare, change):
    """A saved row without its state, lakehouse or pc raised KeyError or TypeError; one with an empty id
    deleted every proof's outputs."""
    row = PROOF | change
    bare._proofs_file.write_text(json.dumps(row) + "\n", encoding="utf-8")
    for call in (lambda: bare.prove_delete_outputs(row["id"]), lambda: bare.prove_verify(row["id"], "dbo.t")):
        with pytest.raises(ValueError, match=r"^That proof can't be used, because its saved record"):
            call()
    assert bare.deleted == []


def test_a_saved_proof_without_its_lakehouse_ids_deletes_nothing(bare):
    bare._proofs_file.write_text(json.dumps(PROOF | {"lakehouse": {"workspace_id": "w"}}) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"^That proof can't be used, because its saved record"):
        bare.prove_delete_outputs(PROOF["id"])
    assert bare.deleted == []


def test_mutated_saved_proofs_are_used_or_refused_by_name(bare, monkeypatch):
    monkeypatch.setattr(_Bare, "_proof_output", lambda *a: (_ for _ in ()).throw(OSError("no table")), raising=False)
    for label, body in [*mutations(PROOF, 7, 60), *deep_mutations(PROOF, 8, 120)]:
        bare._proofs_file.write_bytes(body + b"\n")
        bare.deleted.clear()
        bare.prove_list()
        for call in (lambda: bare.prove_status(PROOF["id"]), lambda: bare.prove_verify(PROOF["id"], "dbo.t"),
                     lambda: bare.prove_delete_outputs(PROOF["id"])):
            try:
                call()
            except (ValueError, LookupError, RuntimeError, OSError):
                pass
        assert all(rel == f"{PROOF_ROOT}/{PROOF['id']}" for _, rel in bare.deleted), label


def test_a_damaged_list_of_packages_seen_in_fabric_is_read_as_what_it_can(bare, monkeypatch):
    """A list, a non-dict entry or deep nesting in fabric_environment.json raised in every environment check."""
    from fabric_desktop import envprofile
    monkeypatch.setattr(envprofile, "_distribution", lambda m: (None, None))  # this PC's packages aren't the point
    seen = {"pandas": {"version": "2.2", "seen_at": "2026-01-01", "python": "3.11"}}
    cells = [{"type": "code", "source": "import pandas\nimport yaml"}]
    for i, (label, body) in enumerate([*mutations(seen, 9, 40), *deep_mutations(seen, 10, 10),
                                       ("dup", b'{"pandas": 1, "pandas": []}')]):
        bare._observed_file.write_bytes(body)
        observed = bare._fabric_observed()
        assert isinstance(observed, dict), label
        envprofile.in_fabric("pandas", observed)
        if i % 10 == 0:  # the whole check reads this PC's packages, which is slow
            bare.notebook_environment("nb", cells)
        bare._remember_fabric_environment({"packages": {"pandas": "2.2"}, "python": "3.11"}, ["pandas"])
        assert bare._fabric_observed()["pandas"]["version"] == "2.2", label


FABRIC_LOG = {"seconds": 1.5, "reads": {"dbo.a": 3}, "writes": {"dbo.t": "overwrite"},
              "files": {"Files/a.csv": {"sha256": "ab", "size": 2}},
              "environment": {"python": "3.11", "packages": {"pandas": "2.2"}}}


def test_a_fabric_log_that_isnt_one_a_proof_writes_is_refused_and_one_that_is_is_used(bare, monkeypatch):
    """A cut-off log.json failed the proof with JSONDecodeError; a list, a text "seconds" or a file without
    its sha256 failed it with AttributeError, TypeError or KeyError."""
    assert prove_service._fabric_log(json.dumps(FABRIC_LOG).encode()) == FABRIC_LOG
    monkeypatch.setattr(prove_service.envprofile, "_distribution", lambda m: (None, None))
    monkeypatch.setattr(_Bare, "_proof_output", lambda *a: (_ for _ in ()).throw(OSError("no table")), raising=False)
    pc_log = {"reads": {}, "writes": {"dbo.t": "overwrite"}, "files": {"Files/a.csv": {"sha256": "ab"}},
              "environment": {"python": "3.11", "packages": {}}}
    for label, body in [*mutations(FABRIC_LOG, 11, 30), *deep_mutations(FABRIC_LOG, 12, 60)]:
        log = prove_service._fabric_log(body)
        if log is None:
            continue
        record = {"id": "p", "inputs": {}, "pc": {"status": "ok"}, "fabric": {"status": "ok"}, "rules": {}}
        bare._proof_verify(record, {}, {}, pc_log, log, "/nowhere", dict)
        assert record["verdict"]["verdict"] in ("same", "differs", "inconclusive", "nothing"), label
        if log.get("seconds") is not None:
            round(max(10 - log["seconds"], 0), 2)
        if log.get("environment"):
            bare._remember_fabric_environment(log["environment"], ["pandas"])


# ---- semantic parity of model definitions

def test_mutated_model_definitions_are_compared_or_test_failed_never_raised():
    from test_model_ossie import _bim
    from fabric_desktop import model_ossie
    logging.getLogger("ossie_microsoft").disabled = True
    try:
        bim = _bim()
        text = model_ossie.export(bim, translate_dax=False)["yaml"]
        cases: list[tuple[str, object, str | None]] = []
        for label, body in deep_mutations(bim, 13, 30):
            cases.append((label, json.loads(body), None))
        for label, body in mutations(bim, 14, 26):
            cases.append((label, body.decode("utf-8", "replace"), None))
        rnd = random.Random(15)
        for i in range(20):
            chars = list(text)
            for _ in range(rnd.randint(1, 4)):
                chars[rnd.randrange(len(chars))] = rnd.choice(["\x00", ":", "&a", "*a", "[", "\t", "\ufeff", "nul", "\n"])
            cases.append((f"yaml {i}", "".join(chars)[: rnd.randrange(len(chars) // 2, len(chars) + 1)],
                          rnd.choice([None, "ossie", "semantic_view"])))
        cases.append(("aliases", "a: &a [x,x,x,x,x,x,x,x]\n" + "".join(
            f"{chr(98 + i)}: &{chr(98 + i)} [{', '.join(['*' + chr(97 + i)] * 8)}]\n" for i in range(8)), None))
        for label, value, kind in cases:
            for compare in (sp.parity_l1, sp.parity_l2):
                report = compare(value, bim, left_kind=kind)
                assert report["summary"] in sp.RESULTS, label
                json.dumps(report, default=str)
    finally:
        logging.getLogger("ossie_microsoft").disabled = False


def test_odd_values_as_a_whole_side_are_test_failed():
    for value in ODD_VALUES:
        assert sp.parity_l1(value, {"model": {}})["summary"] in sp.RESULTS

