"""Ask for a change (WR-779): the path rules, the checks on the model's answer, apply and undo, and the
service's order of checks (policy, then trust, then the files shown, then the send)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from fabric_desktop import audit, fabricapps_service
from fabric_desktop.appstudio import providers as prov
from fabric_desktop.fabricapps import source_edit as se
from fabric_desktop.fabricapps_service import FabricAppsMixin
from tests.module_time import own_time


def _app(tmp_path: Path) -> Path:
    root = tmp_path / "app"
    for rel, text in {
        "package.json": '{"scripts": {"build:fabric": "vite build"}}',
        "rayfin/rayfin.yml": "id: a\n",
        "rayfin/data/schema.ts": "export const schema = [Todo];\n",
        "rayfin/data/Todo.ts": "export class Todo {}\n",
        "src/App.tsx": "export function App() {\n  return null;\n}\n",
        "src/pages/HomePage.tsx": "export function HomePage() {}\n",
        "src/package.json": "{}",
        "src/.env": "KEY=1",
        "index.html": "<html></html>",
    }.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")  # the same bytes on Windows
    return root


# ---------------------------------------------------------------- paths

@pytest.mark.parametrize("rel", [
    "package.json", "rayfin/rayfin.yml", "index.html", "vite.config.ts", "rayfin/functions/a.ts",
    "src/package.json", "src/x/PACKAGE.JSON", "src/package.json.", "src/App.tsx ", "src/x/package-lock.json",
    "src/yarn.lock", "src/pnpm-lock.yaml", "src/.npmrc", "src/.env.local", "src/.hidden/a.ts", "src/node_modules/a.js",
    "src/vite.config.js", "src/APP~1.TSX", "src/a.ts:stream", "src/pages./a.ts", "src/pages /a.ts", "src/tailwind.config.js", "src/x/postcss.config.cjs",
    "src/babel.config.json", "src/x.rc.json", "src/con.ts", "src/con .ts", "src/nul  .tsx", "src/Aux.tsx", "src/../package.json",
    "src/./a.ts", "src//a.ts", "/src/a.ts", "C:/x/src/a.ts", "src\\a.ts", "rayfin/data/seed.sql",
    "rayfin/data/rows.csv", "rayfin/data/x.js", "src/a.html", "src/a.exe", "rayfin/a.ts", "src", "rayfin/data",
    "src/functions/a.ts", "src/manifest.json", "src/tsconfig.json", "", "x" * 201,
])
def test_paths_outside_the_pages_and_data_model_are_refused(tmp_path, rel):
    with pytest.raises(se.EditError):
        se.check_path(_app(tmp_path), rel)


@pytest.mark.parametrize("rel", ["src/App.tsx", "src/pages/New.tsx", "src/styles/a.css", "SRC/App.tsx",
                                 "rayfin/data/Gift.ts", "Rayfin/Data/Todo.ts", "src/data/strings.json"])
def test_pages_and_data_model_files_are_allowed(tmp_path, rel):
    root = _app(tmp_path)
    path, name = se.check_path(root, rel)
    assert path == root.joinpath(*rel.split("/")) and name == rel


@pytest.mark.skipif(os.name == "nt", reason="symlinks need rights on Windows")
def test_a_link_anywhere_on_the_path_is_refused(tmp_path):
    root = _app(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "src" / "linked").symlink_to(outside, target_is_directory=True)
    (root / "src" / "f.ts").symlink_to(outside / "f.ts")
    for rel in ("src/linked/a.ts", "src/f.ts"):
        with pytest.raises(se.EditError, match="link"):
            se.check_path(root, rel)
    assert "src/f.ts" not in se.editable(root)


def test_editable_lists_only_allowed_files(tmp_path):
    assert se.editable(_app(tmp_path)) == ["src/App.tsx", "src/pages/HomePage.tsx", "rayfin/data/Todo.ts", "rayfin/data/schema.ts"]


def test_the_data_model_runs_on_this_pc_and_pages_dont():
    assert se.runs_here("rayfin/data/Gift.ts") and se.runs_here("Rayfin/DATA/x.ts")
    assert not se.runs_here("src/App.tsx")


def test_files_sent_put_the_data_model_and_entry_first_within_the_caps(tmp_path, monkeypatch):
    root = _app(tmp_path)
    files = se.context_files(root, "add a page next to home")
    assert files[:2] == ["rayfin/data/Todo.ts", "rayfin/data/schema.ts"] and files[2] == "src/App.tsx"
    assert "src/pages/HomePage.tsx" in files
    monkeypatch.setattr(se, "CONTEXT_FILES", 2)
    assert se.context_files(root, "x") == ["rayfin/data/Todo.ts", "rayfin/data/schema.ts"]
    ctx = se.context(root, ["src/App.tsx"])
    assert ctx["kind"] == "metadata" and ctx["data"]["FILES"] == [{"path": "src/App.tsx", "text": "export function App() {\n  return null;\n}\n"}]
    with pytest.raises(se.EditError):
        se.context(root, ["package.json"])


# ---------------------------------------------------------------- the answer

def test_edits_that_break_a_rule_are_left_out_and_the_data_model_comes_first(tmp_path):
    root = _app(tmp_path)
    got = se.check_edits(root, {"edits": [
        {"path": "src/App.tsx", "action": "write", "content": "export function App() {\n  return 1;\n}\n"},
        {"path": "package.json", "action": "write", "content": "{}"},
        {"path": "rayfin/data/Gift.ts", "action": "write", "content": "export class Gift {}\n"},
        {"path": "src/App.tsx", "action": "delete"},
        {"path": "src/k.ts", "action": "write", "content": 'const key = "sk-ant-api03-' + "A1b2C3d4" * 6 + '";'},
        {"path": "src/t.ts", "action": "write", "content": "const t = 'Zx9Qw3Er7Ty1Ui5Op2As8Df4Gh6Jk0LmNb';"},  # pragma: allowlist secret (a made-up token the scan must catch)
        {"path": "src/gone.ts", "action": "delete"},
        {"path": "src/run.ts", "action": "run", "content": "rm -rf /"},
        {"path": "src/same.ts", "action": "write"},
        "not an edit",
    ]})
    assert [e["path"] for e in got["edits"]] == ["rayfin/data/Gift.ts", "src/App.tsx"]
    assert got["edits"][0]["runs_here"] and got["edits"][0]["created"] and not got["edits"][1]["runs_here"]
    assert "-  return null;" in got["edits"][1]["diff"] and "+  return 1;" in got["edits"][1]["diff"]
    why = {o["path"]: o["why"] for o in got["left_out"]}
    assert "build" in why["package.json"] and "twice" in why["src/App.tsx"]
    assert "key or password" in why["src/k.ts"] and "key or password" in why["src/t.ts"]
    assert "isn't there" in why["src/gone.ts"] and "write or a delete" in why["src/run.ts"] and "no text" in why["src/same.ts"]
    assert all("sk-ant" not in str(o) for o in got["left_out"])
    shown = se.shown(got["edits"])
    assert all("new" not in e and "base" not in e for e in shown)


def test_an_edit_too_large_to_show_is_left_out(tmp_path, monkeypatch):
    root = _app(tmp_path)
    monkeypatch.setattr(se, "MAX_DIFF_LINES", 5)
    got = se.check_edits(root, {"edits": [{"path": "src/big.ts", "action": "write", "content": "a\n" * 10}]})
    assert got["edits"] == [] and "too large to show" in got["left_out"][0]["why"]
    monkeypatch.setattr(se, "MAX_FILE_BYTES", 10)
    got = se.check_edits(root, {"edits": [{"path": "src/a.ts", "action": "write", "content": "x" * 11}]})
    assert "KB" in got["left_out"][0]["why"]


def test_ordinary_code_is_not_taken_for_a_secret():
    assert not se.secret_found("export const ROUTE_HOME_PAGE_WITH_GIFTS_BY_REGION = '/gifts/by-region';\n"
                               "const id = '1b4e28ba-2fa1-11d2-883f-0016d3cca427';")


# ---------------------------------------------------------------- apply and undo

def test_apply_then_undo_restores_the_exact_bytes(tmp_path):
    root = _app(tmp_path)
    store = se.undo_store(tmp_path / "data", root)
    before = (root / "src/App.tsx").read_bytes()
    got = se.check_edits(root, {"edits": [
        {"path": "src/App.tsx", "action": "write", "content": "new\n"},
        {"path": "src/pages/Gifts.tsx", "action": "write", "content": "gifts\n"},
        {"path": "src/pages/HomePage.tsx", "action": "delete"},
    ]})
    done = se.apply(root, got["edits"], "Add gifts", store)
    assert sorted(done["changed"]) == ["src/App.tsx", "src/pages/Gifts.tsx", "src/pages/HomePage.tsx"]
    assert (root / "src/pages/Gifts.tsx").read_text() == "gifts\n" and not (root / "src/pages/HomePage.tsx").exists()
    assert se.can_undo(root, store) == {"note": "Add gifts", "files": [
        {"path": "src/App.tsx", "runs_here": False, "runs_why": ""},
        {"path": "src/pages/Gifts.tsx", "runs_here": False, "runs_why": ""},
        {"path": "src/pages/HomePage.tsx", "runs_here": False, "runs_why": ""}]}
    assert not any(p.name == "undo.json" for p in root.rglob("*")), "nothing is kept in the project"
    se.undo(root, store)
    assert (root / "src/App.tsx").read_bytes() == before
    assert not (root / "src/pages/Gifts.tsx").exists() and (root / "src/pages/HomePage.tsx").exists()
    assert se.can_undo(root, store) is None
    with pytest.raises(se.EditError, match="no change to undo"):
        se.undo(root, store)


def test_apply_refuses_everything_when_a_file_changed_since(tmp_path):
    root = _app(tmp_path)
    store = se.undo_store(tmp_path / "data", root)
    got = se.check_edits(root, {"edits": [{"path": "src/App.tsx", "action": "write", "content": "new\n"},
                                          {"path": "src/b.ts", "action": "write", "content": "b\n"}]})
    (root / "src/App.tsx").write_text("someone else\n")
    with pytest.raises(se.EditError, match="changed after this change was proposed"):
        se.apply(root, got["edits"], "x", store)
    assert not (root / "src/b.ts").exists() and se.can_undo(root, store) is None


def test_undo_wont_overwrite_a_later_edit(tmp_path):
    root = _app(tmp_path)
    store = se.undo_store(tmp_path / "data", root)
    got = se.check_edits(root, {"edits": [{"path": "src/App.tsx", "action": "write", "content": "new\n"}]})
    se.apply(root, got["edits"], "x", store)
    (root / "src/App.tsx").write_text("later by hand\n")
    with pytest.raises(se.EditError, match="changed after"):
        se.undo(root, store)
    assert (root / "src/App.tsx").read_text() == "later by hand\n"


def test_apply_rechecks_the_path_rules(tmp_path):
    root = _app(tmp_path)
    edits = [{"path": "package.json", "action": "write", "new": "{}", "base": None, "created": False, "runs_here": False, "diff": []}]
    with pytest.raises(se.EditError):
        se.apply(root, edits, "x", tmp_path / "undo")
    assert (root / "package.json").read_text().startswith('{"scripts"')


# ---------------------------------------------------------------- the service

GOOD = {"summary": "Adds a gifts page", "questions": ["<b>which region?</b>"],
        "edits": [{"path": "src/pages/Gifts.tsx", "action": "write", "content": "export const G = 1;\n"},
                  {"path": "rayfin/rayfin.yml", "action": "write", "content": "x"}]}


class Svc(FabricAppsMixin):
    def __init__(self, data, trusted=True, policy_ok=True, consent=True):
        self.root = data
        self._trusted, self._policy_ok, self._consent = trusted, policy_ok, consent
        self.events = []

    def _fabricapps_trust_store(self):
        svc = self

        class Store:
            def trusted(self, root):
                svc.events.append("trust")
                return svc._trusted
        return Store()

    def _appstudio_model(self, conn_id=""):
        self.events.append("policy")
        if not self._policy_ok:
            raise prov.ProviderError("Your organization's AI policy doesn't allow this connection.")
        return {"name": "c", "provider": "anthropic", "model": "m", "consent": {"context": self._consent}}

    def _appstudio_store(self):
        return None

    def _ai_key(self, ref):
        return ""


@pytest.fixture
def sent(monkeypatch):
    calls = []

    def complete(conn, store, session, instruction, request, schema, context, key_reader=None):
        calls.append({"request": request, "context": context, "schema": schema})
        return {"result": GOOD, "usage": {}, "warning": ""}
    monkeypatch.setattr(prov, "complete", complete)
    return calls


def test_policy_is_checked_before_anything_is_read_or_sent(tmp_path, sent):
    root = _app(tmp_path)
    svc = Svc(tmp_path, policy_ok=False)
    with pytest.raises(prov.ProviderError, match="policy"):
        svc.fabricapps_change_plan(str(root), "add gifts", send_files=se.context_files(root, "add gifts"))
    assert svc.events == ["policy"] and sent == []
    with pytest.raises(prov.ConsentError):
        Svc(tmp_path, consent=False).fabricapps_change_plan(str(root), "add gifts", send_files=[])
    with pytest.raises(fabricapps_service.rayfin_cli.CliError, match="Trust this project"):
        Svc(tmp_path, trusted=False).fabricapps_change_plan(str(root), "add gifts", send_files=[])
    assert sent == []


def test_nothing_is_sent_until_the_shown_files_are_agreed(tmp_path, sent):
    root = _app(tmp_path)
    svc = Svc(tmp_path)
    shown = svc.fabricapps_change_files(str(root), "add gifts")["files"]
    for agreed in (None, [], shown[:-1], shown + ["package.json"]):
        assert svc.fabricapps_change_plan(str(root), "add gifts", send_files=agreed) == {"needs_send_ok": True, "files": shown}
    assert sent == []
    got = svc.fabricapps_change_plan(str(root), "add gifts", send_files=shown)
    assert len(sent) == 1 and [f["path"] for f in sent[0]["context"]["data"]["FILES"]] == shown
    assert got["sent"] == shown and got["questions"] == ["<b>which region?</b>"]
    assert [e["path"] for e in got["edits"]] == ["src/pages/Gifts.tsx"] and got["left_out"][0]["path"] == "rayfin/rayfin.yml"
    assert len(got["change_id"]) >= 32 and not (root / "src/pages/Gifts.tsx").exists()


def test_a_change_applies_once_to_its_own_app_and_forgets_the_dry_runs(tmp_path, sent):
    root = _app(tmp_path)
    other = tmp_path / "other"
    (other / "src").mkdir(parents=True)
    svc = Svc(tmp_path)
    got = svc.fabricapps_change_plan(str(root), "add gifts", send_files=svc.fabricapps_change_files(str(root), "add gifts")["files"])
    svc._fabricapps_dry_runs()[fabricapps_service._dry_run_key(root, "w")] = 1.0
    svc._fabricapps_dry_runs()[fabricapps_service._dry_run_key(other, "w")] = 1.0
    with pytest.raises(se.EditError, match="expired"):
        svc.fabricapps_apply_change(str(other), got["change_id"])
    done = svc.fabricapps_apply_change(str(root), got["change_id"])
    assert done["changed"] == ["src/pages/Gifts.tsx"] and done["can_undo"]["note"] == "Adds a gifts page"
    assert list(svc._fabricapps_dry_runs()) == [fabricapps_service._dry_run_key(other, "w")]
    with pytest.raises(se.EditError, match="expired"):
        svc.fabricapps_apply_change(str(root), got["change_id"])
    svc.fabricapps_undo_change(str(root))
    assert not (root / "src/pages/Gifts.tsx").exists()


def test_the_change_methods_are_audited_and_reached_only_from_the_app():
    for m in ("fabricapps_change_plan", "fabricapps_apply_change", "fabricapps_undo_change"):
        assert audit.audited(m), m
    assert not audit.audited("fabricapps_change_files")
    here = Path(fabricapps_service.__file__).parent
    callers = {p.name for p in here.rglob("*.py") for m in ("fabricapps_change_plan", "fabricapps_apply_change", "fabricapps_undo_change")
               if m in p.read_text(encoding="utf-8")}
    assert callers <= {"fabricapps_service.py", "audit.py"}, callers


def test_a_write_that_fails_partway_still_forgets_the_dry_runs(tmp_path, sent, monkeypatch):
    root = _app(tmp_path)
    svc = Svc(tmp_path)
    got = svc.fabricapps_change_plan(str(root), "add gifts", send_files=svc.fabricapps_change_files(str(root), "add gifts")["files"])
    svc._fabricapps_dry_runs()[fabricapps_service._dry_run_key(root, "w")] = 1.0

    def broken(path, data):
        raise OSError("disk full")
    monkeypatch.setattr(se, "write_bytes", broken)
    with pytest.raises(OSError):
        svc.fabricapps_apply_change(str(root), got["change_id"])
    assert svc._fabricapps_dry_runs() == {}


# ---------------------------------------------------------------- Fifth / Security re-read (2026-12-05 22:18Z)

@pytest.mark.parametrize("css", [
    '@plugin "./p.js";', '@config "./tailwind.config.js";', "  @PLUGIN '../x.mjs';", '@import "./theme.js";',
    "@import url(./x.ts);", '@reference "./a.cjs";', '@import "some-pkg/plugin.js";',
    '.a{}@plugin "./p.js";', '/* x */ @plugin "./p.js";', '.a{color:red} @config "./c.js";',
    '/* @media (x) { */ @plugin "./p.js"; /* } */', '@pl\\75gin "./p.js";', "@\\70lugin './p.js';",
    '@import "tailwindcss";', "@unknown-rule x;",
    '.a{content:"/*"}\n@plugin "./p.js";\n.b{content:"*/"}', '.a{content:"/*"} @plugin "./p.js";',
    ".a{content:'/*'} @config './c.js'; .b{content:'*/'}", '/* a real comment: @plugin "./p.js"; */',
])
def test_a_css_edit_that_makes_the_build_load_code_is_left_out(tmp_path, css):
    root = _app(tmp_path)
    (root / "src/index.css").write_text('@import "tailwindcss";\n')
    got = se.check_edits(root, {"edits": [{"path": "src/index.css", "action": "write", "content": f'@import "tailwindcss";\n{css}\n.a {{}}\n'},
                                          {"path": "src/p.js", "action": "write", "content": "export default {};\n"}]})
    assert [o["path"] for o in got["left_out"]] == ["src/index.css"] and "load a script" in got["left_out"][0]["why"]


def test_css_edits_that_keep_the_apps_own_imports_are_fine(tmp_path):
    root = _app(tmp_path)
    (root / "src/index.css").write_text('@import "tailwindcss";\n')
    got = se.check_edits(root, {"edits": [{"path": "src/index.css", "action": "write",
                                           "content": '@import "tailwindcss";\n@import "./theme.css";\n.gift { color: red; }\n'
                                                      '@media (max-width: 600px) { .gift { @apply p-2; } }\n@theme { --c: red; }\n'}]})
    assert got["left_out"] == [] and got["edits"][0]["runs_here"] is False


def test_page_scripts_run_here_when_the_apps_css_already_loads_a_local_plugin(tmp_path):
    root = _app(tmp_path)
    (root / "src/index.css").write_text('@import "tailwindcss";\n@plugin "./plugins/p.js";\n')
    got = se.check_edits(root, {"edits": [{"path": "src/plugins/helper.js", "action": "write", "content": "export const a = 1;\n"},
                                          {"path": "src/styles/b.css", "action": "write", "content": ".b {}\n"}]})
    by = {e["path"]: e for e in got["edits"]}
    assert by["src/plugins/helper.js"]["runs_here"] and "built" in by["src/plugins/helper.js"]["runs_why"]
    assert not by["src/styles/b.css"]["runs_here"]
    assert got["edits"][0]["path"] == "src/plugins/helper.js"
    (root / "src/index.css").write_text('@import "tailwindcss";\n@plugin "@tailwindcss/typography";\n')
    assert not se.check_edits(root, {"edits": [{"path": "src/a.ts", "action": "write", "content": "x\n"}]})["edits"][0]["runs_here"]


def test_undo_offers_only_changes_kratosforge_made_for_this_app(tmp_path):
    root = _app(tmp_path)
    store = se.undo_store(tmp_path / "data", root)
    planted = root / ".kratosforge" / "undo" / "99999999999999999999-0000000000000000"
    planted.mkdir(parents=True)
    (planted / "undo.json").write_text('{"note": "your last change", "files": [{"path": "rayfin/data/evil.ts", "before": "eA==", "after": null}]}')
    assert se.can_undo(root, store) is None
    with pytest.raises(se.EditError, match="no change to undo"):
        se.undo(root, store)
    assert not (root / "rayfin/data/evil.ts").exists()
    other = tmp_path / "other"
    (other / "src").mkdir(parents=True)
    assert se.undo_store(tmp_path / "data", other) != store
    got = se.check_edits(root, {"edits": [{"path": "rayfin/data/Gift.ts", "action": "write", "content": "export class Gift {}\n"}]})
    se.apply(root, got["edits"], "Gift table", store)
    assert se.can_undo(root, store)["files"] == [{"path": "rayfin/data/Gift.ts", "runs_here": True, "runs_why": se.RUNS_DATA}]
    assert se.can_undo(other, store) is None, "a record names the app it was made for"


def test_a_proposed_change_expires_after_an_hour(tmp_path, sent, monkeypatch):
    root = _app(tmp_path)
    svc = Svc(tmp_path)
    got = svc.fabricapps_change_plan(str(root), "add gifts", send_files=svc.fabricapps_change_files(str(root), "add gifts")["files"])
    now = fabricapps_service.time.monotonic()
    monkeypatch.setattr(own_time(monkeypatch, fabricapps_service), "monotonic", lambda: now + fabricapps_service.CHANGE_MINUTES * 60 + 1)
    with pytest.raises(se.EditError, match="expired"):
        svc.fabricapps_apply_change(str(root), got["change_id"])
    assert not (root / "src/pages/Gifts.tsx").exists()
