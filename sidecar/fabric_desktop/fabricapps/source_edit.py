"""Ask for a change (WR-779): a model proposes edits to a Fabric App's own source, the person sees every line,
and only then are they saved.

Security QC's conditions (2026-12-05), each enforced here and not in the UI:

- **Only the app's pages and data model.** A path must be relative, under ``src/`` (page code and styles) or
  ``rayfin/data/`` (``.ts`` only), and pass ``check_path``. That check is case-insensitive and reads each
  path segment the way Windows does: a trailing dot or space (``package.json.`` is package.json on NTFS),
  an 8.3 short name (``~`` and a digit), a stream (``:``), a device name, ``..``, a dot name or a link
  anywhere on the way is refused. ``package.json``, ``rayfin.yml``, every lockfile, ``.npmrc``,
  ``vite.config.*``, ``index.html``, ``.env*``, ``node_modules`` and ``rayfin/functions`` are refused in
  any folder. So a change can't touch the build command, scripts or packages, and ``rayfin up`` still runs
  only the reviewed ``npm run build:fabric``.
- **``rayfin/data`` runs on this PC.** The pinned Rayfin CLI compiles ``rayfin/data/*.ts`` and imports it in
  Node at the dry run and at deploy, and its schema sets the app's Fabric tables. Those edits are marked
  ``runs_here``, listed first and counted on Apply.
- **Build tools don't load new code.** A config file a build tool loads in Node (``tailwind.config.*``,
  ``postcss.config.*``, any ``*.config.*`` or ``*rc.*``) is refused in any folder. Tailwind v4, which every
  template builds with, loads JS from CSS: a CSS edit that adds any at-rule outside a short allowed set
  (``@plugin``, ``@config``, an escaped name, an ``@import`` or ``@reference`` of anything but CSS), anywhere in
  the file, is left out. When the app's CSS already loads a local script that way,
  every page script edit is marked as running on this PC at build.
- **Model output is data.** Nothing in it runs: the schema has no command field, and every edit is checked
  (size, text only, secret scan). An edit that fails is left out and listed, never half applied.
- **What's shown is what's applied.** Each file's diff is capped (MAX_DIFF_LINES); an edit whose diff
  doesn't fit is left out, so nothing is hidden past the fold.
- **Undo can't overwrite a later edit.** Apply keeps each file's old bytes and the digest of what it wrote
  in KratosForge's own data folder (undo_store), never in the project. Undo restores them only when every
  file still has the digest Apply wrote.
"""

from __future__ import annotations

import base64
import difflib
import hashlib
import math
import os
import re
import secrets as _secrets
import time
from pathlib import Path
from typing import Any

from .. import b64, redact, trees
from ..jsonfile import read_json, unlink, write_bytes, write_json

MAX_REQUEST = 2000
MAX_EDITS = 20
MAX_FILE_BYTES = 256 * 1024  # one file the model writes
MAX_CHANGE_BYTES = 1024 * 1024  # all of one change
MAX_DIFF_LINES = 400  # one file's diff as shown; a longer one is left out
MAX_SHOWN_LINES = 1500  # every diff in one change
CONTEXT_FILES = 12
CONTEXT_FILE_BYTES = 64 * 1024
CONTEXT_BYTES = 200 * 1024
MAX_LISTED = 2000
UNDO_KEPT = 20
_STEP = re.compile(r"^\d{20}-[0-9a-f]{16}$")

AREAS: dict[tuple[str, ...], frozenset[str]] = {
    ("src",): frozenset({".ts", ".tsx", ".js", ".jsx", ".css", ".json", ".svg", ".md"}),
    ("rayfin", "data"): frozenset({".ts"}),
}
REFUSED = frozenset({"package.json", "rayfin.yml", "rayfin.yaml", "package-lock.json", "npm-shrinkwrap.json",
                     "yarn.lock", "pnpm-lock.yaml", "bun.lockb", ".npmrc", ".yarnrc", ".yarnrc.yml", "index.html",
                     "node_modules", "functions", "tsconfig.json", "rayfin.config.json", "manifest.json"})
_REFUSED_PREFIXES = ("vite.config.", "vitest.config.", ".env")
# Build tools load a file named like this in Node: tailwind.config.js, postcss.config.cjs, babel.config.json...
_CONFIG_NAME = re.compile(r"(?i)(^|[.\-_])(config|rc)(\.[a-z0-9]+)+$")
# CSS that makes the build load code in Node: Tailwind v4's @plugin and @config, and an @import or @reference
# of anything but a .css file (a package import such as "tailwindcss" an app already has is kept as it is).
# At-rules a CSS edit may add. Anything else (Tailwind v4's @plugin and @config load JS in Node at build), an
# @import or @reference of anything but a .css file, or an escaped at-rule name, may only stay as the app had it.
_CSS_SAFE_RULES = frozenset({"media", "supports", "keyframes", "-webkit-keyframes", "layer", "font-face", "theme",
                             "utility", "variant", "custom-variant", "apply", "source", "container", "property", "page",
                             "charset", "counter-style", "font-feature-values", "starting-style", "scope", "namespace"})
# Strings and comments in one pass, so a "/*" inside a string doesn't open a comment.
_CSS_STRING_OR_COMMENT = re.compile(r"""("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|/\*.*?(?:\*/|$)""", re.S)
_CSS_AT = re.compile(r"@(-?(?:[A-Za-z0-9_-]|\\.)+)([^;{}]*)")
_CSS_TARGET = re.compile(r"""['"]([^'"]+)['"]|url\(\s*([^)\s]+)\s*\)""")
_SCRIPTS = frozenset({".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"})
_DEVICES = frozenset({"con", "prn", "aux", "nul", "conin$", "conout$", *(f"com{i}" for i in range(10)),
                      *(f"lpt{i}" for i in range(10))})
_BAD_CHARS = re.compile(r'[<>:"|?*\\\x00-\x1f]')
_SHORT_NAME = re.compile(r"~\d")
_TOKEN = re.compile(r"[A-Za-z0-9+/_\-]{32,}")

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "edits"],
    "properties": {
        "summary": {"type": "string", "maxLength": 300},
        "edits": {"type": "array", "maxItems": MAX_EDITS, "items": {
            "type": "object", "additionalProperties": False, "required": ["path", "action"],
            "properties": {
                "path": {"type": "string", "maxLength": 200, "description": "A path from EDITABLE, or a new one under src/ or rayfin/data/"},
                "action": {"type": "string", "enum": ["write", "delete"]},
                "content": {"type": "string", "description": "write: the whole new file"},
            }}},
        "questions": {"type": "array", "items": {"type": "string", "maxLength": 300}, "maxItems": 3},
    },
}

INSTRUCTION = (
    "Change the Microsoft Fabric App (a Rayfin project: React pages under src/, data model classes under "
    "rayfin/data/) as the person asks, and nothing else. Answer with a short summary and a list of edits. Each "
    "edit writes a whole file (path and its complete new content) or deletes one. Only paths under src/ or "
    "rayfin/data/ can change; package.json, rayfin.yml, lockfiles and configuration can't, so don't add packages "
    "or scripts. Keep every text field in rayfin/data/ to a max length. Never put keys, passwords or tokens in "
    "code. FILES holds the current text of some files, EDITABLE lists every file that may change. If the request "
    "can't be done within these rules, make no edits and ask up to three short questions.")


class EditError(ValueError):
    pass


# ---------------------------------------------------------------- paths


def _area(parts: list[str]) -> tuple[str, ...] | None:
    low = [p.lower() for p in parts]
    for area in AREAS:
        if tuple(low[:len(area)]) == area and len(low) > len(area):
            return area
    return None


def _segment_problem(seg: str) -> str | None:
    low = seg.lower()
    if not seg or seg in (".", ".."):
        return "isn't a plain path"
    if seg != seg.rstrip(". "):
        return "ends in a dot or space"
    if _BAD_CHARS.search(seg):
        return "has a character Windows doesn't allow in a name"
    if _SHORT_NAME.search(seg):
        return "looks like a Windows short name"
    if seg.startswith("."):
        return "is a hidden or settings file"
    if low in REFUSED or low.startswith(_REFUSED_PREFIXES) or _CONFIG_NAME.search(Path(low).stem + Path(low).suffix):
        return "sets how the app builds or what it installs"
    if low.split(".")[0].rstrip(" ") in _DEVICES:
        return "is a Windows device name"
    return None


def _is_link(path: Path) -> bool:
    try:
        return path.is_symlink() or bool(getattr(path, "is_junction", lambda: False)())
    except OSError:
        return True


def check_path(root: Path, rel: Any) -> tuple[Path, str]:
    """(the file, its path as the app names it) for a path an edit may touch, else EditError saying why."""
    if not isinstance(rel, str) or not rel or len(rel) > 200:
        raise EditError("isn't a path")
    if rel.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", rel):
        raise EditError("isn't inside the app")
    parts = rel.split("/")
    for seg in parts:
        why = _segment_problem(seg)
        if why:
            raise EditError(why)
    area = _area(parts)
    if area is None:
        raise EditError("isn't under src/ or rayfin/data/")
    if Path(parts[-1]).suffix.lower() not in AREAS[area]:
        raise EditError("isn't a kind of file the AI can change here")
    here = root
    for seg in parts:
        here = here / seg
        if os.path.lexists(here) and _is_link(here):
            raise EditError("goes through a link")
    if here.exists() and not here.is_file():
        raise EditError("is a folder")
    try:
        here.resolve().relative_to(root.resolve())
    except (OSError, ValueError):
        raise EditError("isn't inside the app") from None
    return here, "/".join(parts)


def runs_here(rel: str) -> bool:
    """A file the Rayfin CLI runs in Node at the dry run and deploy (and that sets the app's Fabric tables)."""
    return _area(rel.split("/")) == ("rayfin", "data")


def _css_target(args: str) -> str:
    t = _CSS_TARGET.search(args)
    return (t.group(1) or t.group(2) or "").strip("'\"") if t else ""


def _css_rules(text: str, strip_comments: bool = True) -> list[tuple[str, str]]:
    """Every at-rule in ``text`` (name, and its target for @import, @reference, @plugin and @config), wherever
    it is: after other rules on a line, after a comment, anywhere. Comments are removed first (strings kept),
    unless ``strip_comments`` is off."""
    if strip_comments:
        text = _CSS_STRING_OR_COMMENT.sub(lambda m: m.group(1) or " ", text)
    out = []
    for m in _CSS_AT.finditer(text):
        name = m.group(1).lower()
        out.append((name, _css_target(m.group(2)) if name in ("import", "reference", "plugin", "config") else ""))
    return out


def _css_risky(name: str, target: str) -> bool:
    if "\\" in name:
        return True
    if name in ("import", "reference"):
        return not target.lower().split("?")[0].endswith(".css")
    return name not in _CSS_SAFE_RULES


def _gains(old: list[tuple[str, str]], new: list[tuple[str, str]]) -> bool:
    had: dict[tuple[str, str], int] = {}
    for rule in old:
        if _css_risky(*rule):
            had[rule] = had.get(rule, 0) + 1
    for rule in new:
        if _css_risky(*rule):
            if had.get(rule, 0) <= 0 or "\\" in rule[0]:
                return True
            had[rule] -= 1
    return False


def css_gains_code(old: str, new: str) -> bool:
    """``new`` CSS has more of any at-rule outside the allowed set than ``old`` had (an @plugin, @config, an
    @import of anything but CSS, an escaped name...), so the edit could make the build load code. Checked with
    comments removed and again on the raw text, so a comment that isn't one can't hide a rule (fail closed:
    an @plugin added inside a real comment is refused too)."""
    return (_gains(_css_rules(old), _css_rules(new))
            or _gains(_css_rules(old, strip_comments=False), _css_rules(new, strip_comments=False)))


def project_plugins(root: Path) -> bool:
    """Whether any CSS under src/ already loads a local script at build time (@plugin or @config with a path):
    then every page script may run on this PC at the dry run and deploy, so their edits are marked."""
    for rel in editable(root):
        if not rel.lower().endswith(".css"):
            continue
        text = _read_text(root / rel, MAX_FILE_BYTES) or ""
        for name, target in _css_rules(text) + _css_rules(text, strip_comments=False):
            if (name in ("plugin", "config") or "\\" in name) and (target.startswith((".", "/")) or "\\" in name):
                return True
    return False


RUNS_DATA = "Runs on this PC at deploy and changes the app's Fabric tables"
RUNS_BUILD = "Runs on this PC when the app is built (a CSS @plugin or @config loads the app's scripts)"


def editable(root: Path) -> list[str]:
    """Every file an edit may change now, as the app names them. Links and refused names are skipped."""
    out: list[str] = []
    for area in AREAS:
        base = root.joinpath(*area)
        if not base.is_dir() or _is_link(base) or any(_is_link(root.joinpath(*area[:i + 1])) for i in range(len(area))):
            continue
        for here, dirs, files in os.walk(base, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not _segment_problem(d) and not _is_link(Path(here) / d))
            for name in sorted(files):
                rel = Path(here, name).relative_to(root).as_posix()
                try:
                    check_path(root, rel)
                except EditError:
                    continue
                out.append(rel)
                if len(out) >= MAX_LISTED:
                    return out
    return out


# ---------------------------------------------------------------- what's sent


def _read_text(path: Path, limit: int) -> str | None:
    try:
        with open(path, "rb") as f:
            data = f.read(limit + 1)
    except OSError:
        return None
    if len(data) > limit or b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def context_files(root: Path, request: str) -> list[str]:
    """The files sent with a request (shown to the person before anything is sent): the data model, the app's
    entry files, then the files whose names the request mentions, within CONTEXT_FILES and CONTEXT_BYTES."""
    words = {w for w in re.findall(r"[a-z0-9]{3,}", request.lower())}
    def score(rel: str) -> tuple[int, str]:
        low = rel.lower()
        name = Path(low).stem
        s = 0
        if runs_here(rel):
            s += 100
        if name in ("app", "main"):
            s += 50
        s += sum(10 for w in words if w in low)
        return (-s, rel)
    chosen: list[str] = []
    total = 0
    for rel in sorted(editable(root), key=score):
        if len(chosen) >= CONTEXT_FILES:
            break
        try:
            size = (root / rel).stat().st_size
        except OSError:
            continue
        if size > CONTEXT_FILE_BYTES or total + size > CONTEXT_BYTES:
            continue
        chosen.append(rel)
        total += size
    return chosen


def context(root: Path, files: list[str]) -> dict[str, Any]:
    """The DATA block: every editable path, and the text of ``files``. Secrets are redacted again on the way out
    (providers.build_messages)."""
    texts = []
    for rel in files:
        path, rel = check_path(root, rel)
        text = _read_text(path, CONTEXT_FILE_BYTES)
        if text is not None:
            texts.append({"path": rel, "text": redact.secrets(text)})
    return {"kind": "metadata", "data": {"EDITABLE": editable(root), "FILES": texts}}


# ---------------------------------------------------------------- the model's answer


def _entropy(s: str) -> float:
    counts = {c: s.count(c) for c in set(s)}
    return -sum(n / len(s) * math.log2(n / len(s)) for n in counts.values())


def secret_found(text: str) -> bool:
    """Credential-shaped text: redact's patterns, or a long random-looking token with letters and digits."""
    if redact.secrets(text) != text:
        return True
    for m in _TOKEN.finditer(text):
        tok = m.group(0)
        if (any(c.isdigit() for c in tok) and any(c.isupper() for c in tok) and any(c.islower() for c in tok)
                and _entropy(tok) > 4.3):
            return True
    return False


def digest(data: bytes | None) -> str | None:
    return None if data is None else hashlib.sha256(data).hexdigest()


def _current(path: Path) -> bytes | None:
    try:
        with open(path, "rb") as f:
            return f.read(MAX_FILE_BYTES * 4 + 1)
    except FileNotFoundError:
        return None


def _diff(rel: str, old: str, new: str) -> list[str]:
    return list(difflib.unified_diff(old.splitlines(), new.splitlines(), f"a/{rel}", f"b/{rel}", lineterm=""))


def check_edits(root: Path, result: dict[str, Any]) -> dict[str, Any]:
    """The edits that pass every rule, each with its diff, the data model's first; and the ones left out, with
    why. Writes nothing."""
    kept: list[dict[str, Any]] = []
    left_out: list[dict[str, str]] = []
    seen: set[str] = set()
    plugins = project_plugins(root)
    total = shown = 0
    raw = result.get("edits") if isinstance(result, dict) else None
    for item in (raw if isinstance(raw, list) else [])[:MAX_EDITS]:
        rel = str(item.get("path", ""))[:200] if isinstance(item, dict) else ""
        try:
            path, rel = check_path(root, rel)
            if rel.lower() in seen:
                raise EditError("is changed twice")
            action = item.get("action")
            before = _current(path)
            if before is not None and (len(before) > MAX_FILE_BYTES * 4 or b"\x00" in before):
                raise EditError("isn't a text file the AI can change")
            old = before.decode("utf-8") if before is not None else ""
            if action == "delete":
                if before is None:
                    raise EditError("isn't there to delete")
                new_bytes = None
                new = ""
            elif action == "write":
                new = item.get("content")
                if not isinstance(new, str) or "\x00" in new:
                    raise EditError("has no text")
                new_bytes = new.encode("utf-8")
                if len(new_bytes) > MAX_FILE_BYTES:
                    raise EditError(f"is over {MAX_FILE_BYTES // 1024} KB")
                if new_bytes == before:
                    raise EditError("doesn't change")
                if secret_found(new):
                    raise EditError("looks like it holds a key or password")
                if path.suffix.lower() == ".css" and css_gains_code(old, new):
                    raise EditError("makes the build load a script (@plugin, @config or an @import that isn't CSS)")
            else:
                raise EditError("isn't a write or a delete")
            if total + len(new_bytes or b"") > MAX_CHANGE_BYTES:
                raise EditError("makes the change too large")
            lines = _diff(rel, old, new)
            if len(lines) > MAX_DIFF_LINES or shown + len(lines) > MAX_SHOWN_LINES:
                raise EditError("is too large to show")
        except (EditError, UnicodeDecodeError) as exc:
            why = str(exc) if isinstance(exc, EditError) else "isn't a text file the AI can change"
            left_out.append({"path": redact.secrets(rel) or "(no path)", "why": why})
            continue
        seen.add(rel.lower())
        total += len(new_bytes or b"")
        shown += len(lines)
        kept.append({"path": rel, "action": action, "new": None if new_bytes is None else new,
                     "base": digest(before), "created": before is None, "diff": lines,
                     **_runs(rel, plugins)})
    kept.sort(key=lambda e: (not e["runs_here"], e["path"]))
    return {"edits": kept, "left_out": left_out}


def _runs(rel: str, plugins: bool) -> dict[str, Any]:
    if runs_here(rel):
        return {"runs_here": True, "runs_why": RUNS_DATA}
    if plugins and Path(rel).suffix.lower() in _SCRIPTS:
        return {"runs_here": True, "runs_why": RUNS_BUILD}
    return {"runs_here": False, "runs_why": ""}


def shown(edits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The edits as the UI gets them (the new text stays in the engine)."""
    return [{k: e[k] for k in ("path", "action", "created", "runs_here", "runs_why", "diff")} for e in edits]


# ---------------------------------------------------------------- apply and undo


def undo_store(data: Path, root: Path) -> Path:
    """Where Undo's records for the app at ``root`` are kept: in KratosForge's own data folder, never in the
    project, so a project can't plant a change for Undo to make."""
    return data / "appstudio" / "fabric-app-undo" / hashlib.sha256(str(root).lower().encode("utf-8")).hexdigest()[:32]


def apply(root: Path, edits: list[dict[str, Any]], note: str, store: Path) -> dict[str, Any]:
    """Save the edits, each checked again (path rules, and the file is still what the plan saw), keeping what
    Undo needs in ``store`` first. Refuses everything when any file changed. Caller holds the write lock."""
    planned = []
    for e in edits:
        path, rel = check_path(root, e["path"])
        if digest(_current(path)) != e["base"]:
            raise EditError(f"{rel} changed after this change was proposed, so nothing was applied. Propose the change again.")
        planned.append((path, rel, e))
    step = f"{time.time_ns():020d}-{_secrets.token_hex(8)}"  # sorts in the order the changes were made
    entries = []
    for path, rel, e in planned:
        before = _current(path)
        after = None if e["new"] is None else e["new"].encode("utf-8")
        entries.append({"path": rel, "before": None if before is None else base64.b64encode(before).decode("ascii"), "after": digest(after)})
    write_json(store / step / "undo.json", {"root": str(root), "note": str(note)[:300], "files": entries})
    for path, _rel, e in planned:
        if e["new"] is None:
            unlink(path)
        else:
            write_bytes(path, e["new"].encode("utf-8"))
    _prune(store)
    return {"changed": [rel for _p, rel, _e in planned], "undo": step}


def _steps(store: Path) -> list[Path]:
    if not store.is_dir():
        return []
    return sorted(p for p in store.iterdir() if _STEP.fullmatch(p.name) and (p / "undo.json").is_file())


def _prune(store: Path) -> None:
    for old in _steps(store)[:-UNDO_KEPT]:
        trees.remove(old)


def _record(root: Path, store: Path) -> tuple[Path, dict[str, Any]] | None:
    steps = _steps(store)
    if not steps:
        return None
    data = read_json(steps[-1] / "undo.json", {})
    if not isinstance(data, dict) or data.get("root") != str(root) or not isinstance(data.get("files"), list):
        raise EditError("The undo record can't be read, so nothing was changed.")
    return steps[-1], data


def can_undo(root: Path, store: Path) -> dict[str, Any] | None:
    """What Undo would take back (its note, and each file it would put back, marked when it runs on this PC),
    or None. Shown before Undo runs."""
    try:
        got = _record(root, store)
    except EditError:
        return None
    if got is None:
        return None
    plugins = project_plugins(root)
    files = [{"path": str(f.get("path")), **_runs(str(f.get("path")), plugins)} for f in got[1]["files"] if isinstance(f, dict)]
    return {"note": str(got[1].get("note") or "the last change"), "files": files}


def undo(root: Path, store: Path) -> dict[str, Any]:
    """Take back the last applied change, only when every file it wrote is still exactly as it wrote it."""
    got = _record(root, store)
    if got is None:
        raise EditError("There's no change to undo.")
    step, data = got
    planned = []
    for f in data["files"]:
        path, rel = check_path(root, f.get("path") if isinstance(f, dict) else None)
        if digest(_current(path)) != f.get("after"):
            raise EditError(f"{rel} changed after the last change was applied, so Undo didn't put anything back. Change that file back by hand if you need to.")
        before = f.get("before")
        planned.append((path, rel, None if before is None else b64.decode_exact(str(before))))
    for path, _rel, before in planned:
        if before is None:
            if path.exists():
                unlink(path)
        else:
            write_bytes(path, before)
    trees.remove(step)
    return {"restored": [rel for _p, rel, _b in planned], "note": str(data.get("note") or "")}


def new_change_id() -> str:
    return _secrets.token_urlsafe(24)  # 192 bits


def describe_request(text: Any) -> str:
    clean = " ".join(str(text or "").split())
    if not clean:
        raise EditError("Say what to change first.")
    if len(clean) > MAX_REQUEST:
        raise EditError(f"Keep the request under {MAX_REQUEST} characters.")
    return clean
