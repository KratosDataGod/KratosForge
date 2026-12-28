"""Each platform's own commands, where they sit, and where KratosForge stands on each (docs/native-commands.md).

A developer who knows Microsoft Fabric, Databricks or Snowflake should find the commands they know in the
places they know, under the names they know. ``native_commands.json`` is that inventory: one record per
command the platform itself offers (a navigation entry, a New menu item, a notebook or SQL editor command),
with its menu path and order in the platform's own interface, the public page that documents it, and one
availability state for KratosForge. KratosForge's own extras are records too, so every command a screen
could show is classified in one place.

States (Chris's native UI fidelity brief, 2026-12-27; the letter is the brief's):

    native_full     A  the platform has it, and KratosForge's version is built and independently verified
    native_partial  B  the platform has it; KratosForge does some of it (``limits`` says what it doesn't)
    native_missing  C  the platform has it; KratosForge doesn't yet. Shown grayed out where the platform
                       puts it, and always names a parity gap (``gap``) so the missing work is tracked
    exclusive       D  KratosForge's own, with no command of the platform's behind it (``value`` says why)
    cloud           E  works, but needs a connection to the platform (``connection`` names which)
    contextual      F  never stored: worked out while the app runs (a missing selection, sign-in or
                       permission), from a stored state; it never makes a command look unimplemented
    unverified      G  built (or the platform's side unconfirmed), but not yet verified (``verify`` says what
                       is still to check). Never shown as fully supported

Rules ``validate`` enforces, so the inventory can't claim more than it shows:

- A platform record (every one but KratosForge's own extras, and connected commands that have no platform
  command behind them) names a documentation page on the platform's own documentation site, the date it was
  checked and how sure the record is: ``hands_on`` (seen in the product), ``documented`` (the page says so)
  or ``inferred`` (the page implies it: for example an item's category or a menu's order).
- native_full needs ``verified``: what independent check backs it, with a date. Tests alone aren't enough.
- Every state but native_missing points at what KratosForge has: a feature id from
  docs/product/FEATURE_INVENTORY.json, a page, an action from the notebook's commands, or a place (``where``).
- native_missing points at nothing of KratosForge's and names a gap ``NPG-nnnn``. Several commands may
  share one gap (one work item for one missing capability, on several platforms).
- ``label`` is the name KratosForge shows today when it differs from the platform's (a terminology gap the
  scorecard counts); without it, KratosForge uses the platform's own name.
- Ids are unique, and two records in the same menu never share an order.

Nothing here reads a tenant, decides what a person may do, or changes a screen: screens read it, and the
engine stays the authority on what may run.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .skins import NOTEBOOK_COMMANDS

SCHEMA = "kratosforge.native-commands/1"
DATA = Path(__file__).with_name("native_commands.json")
PLATFORMS = {"fabric": "Microsoft Fabric", "databricks": "Databricks", "snowflake": "Snowflake"}
# Where in the platform's interface a command sits.
SURFACES = {
    "navigation": "Navigation",
    "new_item": "New menu",
    "notebook": "Notebook",
    "sql_editor": "SQL editor",
}
# state -> (the brief's letter, the words a person is shown)
STATES = {
    "native_full": ("A", "Supported"),
    "native_partial": ("B", "Partly supported"),
    "native_missing": ("C", "Not yet in KratosForge"),
    "exclusive": ("D", "KratosForge exclusive"),
    "cloud": ("E", "Needs a connection"),
    "contextual": ("F", "Not available here"),
    "unverified": ("G", "Not yet verified"),
}
STORED_STATES = tuple(s for s in STATES if s != "contextual")
NATIVE_STATUS = ("ga", "preview", "edition", "region", "tenant", "permission")
CONFIDENCE = ("hands_on", "documented", "inferred")
# The platforms' own documentation sites: a record cites the platform, never a third party.
DOC_HOSTS = {
    "fabric": ("learn.microsoft.com",),
    "databricks": ("learn.microsoft.com", "docs.databricks.com"),
    "snowflake": ("docs.snowflake.com",),
}
CONNECTIONS = tuple(PLATFORMS)
MAX_URL = 300
KEYS = {"id", "platform", "surface", "menu", "order", "shortcut", "native", "kf"}
NATIVE_KEYS = {"status", "doc", "checked", "confidence"}
KF_KEYS = {"state", "feature", "page", "action", "where", "label", "limits", "gap", "value", "connection",
           "verify", "verified"}
REFERENCES = ("feature", "page", "action", "where")

_ID = re.compile(r"(fabric|databricks|snowflake)\.[a-z_]+\.[a-z0-9_]{1,60}", re.ASCII)
_GAP = re.compile(r"NPG-\d{4}", re.ASCII)
_FEAT = re.compile(r"FEAT-[A-Z]{2,5}-\d{2}", re.ASCII)
_PAGE = re.compile(r"[a-z][A-Za-z0-9]{0,39}", re.ASCII)
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)
_TEXT_BAD = re.compile(r"[\x00-\x1f\x7f<{}\\]")


class InventoryError(ValueError):
    """An inventory that can't be used, with every reason found."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("The native command inventory can't be used: " + "; ".join(problems))


def _text(value: Any, where: str, problems: list[str], limit: int = 200) -> None:
    if not isinstance(value, str) or not value.strip():
        problems.append(f"{where} must be text")
    elif len(value) > limit:
        problems.append(f"{where} is longer than {limit} characters")
    elif _TEXT_BAD.search(value):
        problems.append(f"{where} can't hold control characters, < {{ }} or \\")


def _native(rec: dict[str, Any], where: str, problems: list[str]) -> None:
    native = rec.get("native")
    if not isinstance(native, dict):
        problems.append(f"{where}: native must say where the platform documents it")
        return
    extra = sorted(set(native) - NATIVE_KEYS)
    if extra:
        problems.append(f"{where}: native has keys it can't hold: {', '.join(extra)}")
    if native.get("status") not in NATIVE_STATUS:
        problems.append(f"{where}: native.status must be one of {', '.join(NATIVE_STATUS)}")
    if native.get("confidence") not in CONFIDENCE:
        problems.append(f"{where}: native.confidence must be one of {', '.join(CONFIDENCE)}")
    if not isinstance(native.get("checked"), str) or not _DATE.fullmatch(native["checked"]):
        problems.append(f"{where}: native.checked must be a date, YYYY-MM-DD")
    doc = native.get("doc")
    url = urlparse(doc) if isinstance(doc, str) and len(doc) <= MAX_URL else None
    allowed = DOC_HOSTS.get(str(rec.get("platform")), ())
    if not url or url.scheme != "https" or url.hostname not in allowed:
        hosts = ", ".join(allowed) or "the platform's documentation site"
        problems.append(f"{where}: native.doc must be an https page on {hosts}, at most {MAX_URL} characters")


def _kf(rec: dict[str, Any], where: str, problems: list[str]) -> None:
    kf = rec.get("kf")
    if not isinstance(kf, dict):
        problems.append(f"{where}: kf must say where KratosForge stands")
        return
    extra = sorted(set(kf) - KF_KEYS)
    if extra:
        problems.append(f"{where}: kf has keys it can't hold: {', '.join(extra)}")
    state = kf.get("state")
    if state not in STORED_STATES:
        problems.append(f"{where}: kf.state must be one of {', '.join(STORED_STATES)}"
                        + (" (contextual is worked out while the app runs, never stored)" if state == "contextual" else ""))
        return
    for f in kf.get("feature", []) if isinstance(kf.get("feature", []), list) else [None]:
        if not isinstance(f, str) or not _FEAT.fullmatch(f):
            problems.append(f"{where}: kf.feature must list FEATURE_INVENTORY ids such as FEAT-NB-01")
            break
    if "page" in kf and (not isinstance(kf["page"], str) or not _PAGE.fullmatch(kf["page"])):
        problems.append(f"{where}: kf.page must be a page id")
    if "action" in kf and kf["action"] not in NOTEBOOK_COMMANDS:
        problems.append(f"{where}: kf.action must be one of the notebook's commands")
    for key in ("where", "label", "limits", "value", "verify"):
        if key in kf:
            _text(kf[key], f"{where}: kf.{key}", problems)
    refers = any(kf.get(k) for k in REFERENCES)
    if state == "native_missing":
        if refers:
            problems.append(f"{where}: a missing command can't point at KratosForge's feature, page, action or place")
        if not isinstance(kf.get("gap"), str) or not _GAP.fullmatch(kf["gap"]):
            problems.append(f"{where}: a missing command must name its parity gap, NPG-nnnn")
    else:
        if "gap" in kf:
            problems.append(f"{where}: only a missing command names a parity gap")
        if not refers:
            problems.append(f"{where}: kf must point at what KratosForge has: feature, page, action or where")
    if state == "native_partial" and "limits" not in kf:
        problems.append(f"{where}: a partly supported command must say what it doesn't do (limits)")
    if state == "native_full":
        verified = kf.get("verified")
        if not isinstance(verified, str) or not _DATE.search(verified):
            problems.append(f"{where}: a supported command needs verified: the independent check, with its date")
        else:
            _text(verified, f"{where}: kf.verified", problems)
    elif "verified" in kf:
        problems.append(f"{where}: only a supported command carries verified")
    if state == "unverified" and "verify" not in kf:
        problems.append(f"{where}: an unverified command must say what is still to check (verify)")
    if state == "exclusive":
        if rec.get("native") is not None:
            problems.append(f"{where}: an exclusive command has no platform command behind it (native must be null)")
        if "value" not in kf:
            problems.append(f"{where}: an exclusive command must say what it adds (value)")
    if state == "cloud" and kf.get("connection") not in CONNECTIONS:
        problems.append(f"{where}: a command that needs a connection must name it: {', '.join(CONNECTIONS)}")
    if state != "cloud" and "connection" in kf:
        problems.append(f"{where}: only a command that needs a connection names one")


def validate(data: Any) -> list[dict[str, Any]]:
    """The inventory's records, checked. Raises InventoryError with every problem found."""
    problems: list[str] = []
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise InventoryError([f"schema must be {SCHEMA}"])
    records = data.get("commands")
    if not isinstance(records, list) or not records:
        raise InventoryError(["commands must be a list of records"])
    seen: set[str] = set()
    places: set[tuple[Any, ...]] = set()
    for i, rec in enumerate(records):
        where = f"commands[{i}]"
        if not isinstance(rec, dict):
            problems.append(f"{where} must be a record")
            continue
        rid = rec.get("id")
        if not isinstance(rid, str) or not _ID.fullmatch(rid):
            problems.append(f"{where}: id must be platform.surface.name in lower case")
        else:
            where = rid
            if rid in seen:
                problems.append(f"{rid} is listed twice")
            seen.add(rid)
            if rid.split(".")[:2] != [rec.get("platform"), rec.get("surface")]:
                problems.append(f"{rid}: id must start with its platform and surface")
        extra = sorted(set(rec) - KEYS)
        if extra:
            problems.append(f"{where} has keys it can't hold: {', '.join(extra)}")
        if rec.get("platform") not in PLATFORMS:
            problems.append(f"{where}: platform must be one of {', '.join(PLATFORMS)}")
        if rec.get("surface") not in SURFACES:
            problems.append(f"{where}: surface must be one of {', '.join(SURFACES)}")
        menu = rec.get("menu")
        if not isinstance(menu, list) or not 1 <= len(menu) <= 4:
            problems.append(f"{where}: menu must be the path to it, 1 to 4 names")
            menu = []
        for name in menu:
            _text(name, f"{where}: menu", problems, 60)
        order = rec.get("order")
        if not isinstance(order, int) or isinstance(order, bool) or not 0 <= order <= 99:
            problems.append(f"{where}: order must be a whole number from 0 to 99")
        elif menu:
            place = (rec.get("platform"), rec.get("surface"), tuple(menu[:-1]), order)
            if place in places:
                problems.append(f"{where}: another command in {' > '.join(menu[:-1]) or 'the top level'} has order {order}")
            places.add(place)
        if "shortcut" in rec:
            _text(rec["shortcut"], f"{where}: shortcut", problems, 40)
        kf_raw = rec.get("kf")
        kf: dict[str, Any] = kf_raw if isinstance(kf_raw, dict) else {}
        # A KratosForge extra has no platform command behind it; a command that needs a connection may have
        # one (Run in Fabric) or not (Publish to OneLake).
        if kf.get("state") not in ("exclusive", "cloud") or rec.get("native") is not None:
            _native(rec, where, problems)
        _kf(rec, where, problems)
    if problems:
        raise InventoryError(problems)
    return records


@lru_cache(maxsize=1)
def commands() -> tuple[dict[str, Any], ...]:
    """Every record in the shipped inventory, checked once."""
    return tuple(validate(json.loads(DATA.read_text(encoding="utf-8"))))


def menu(platform: str, surface: str) -> list[dict[str, Any]]:
    """One platform's commands on one surface, in the platform's own order: parents first, then order."""
    if platform not in PLATFORMS or surface not in SURFACES:
        raise ValueError("unknown platform or surface")
    rows = [r for r in commands() if r["platform"] == platform and r["surface"] == surface]
    return sorted(rows, key=lambda r: ([*r["menu"][:-1]], r["order"], r["menu"][-1]))


def gaps() -> dict[str, list[str]]:
    """Each parity gap and the commands that wait on it, so one missing capability is one work item."""
    out: dict[str, list[str]] = {}
    for r in commands():
        if r["kf"]["state"] == "native_missing":
            out.setdefault(r["kf"]["gap"], []).append(r["id"])
    return dict(sorted(out.items()))


def scorecard(platform: str) -> dict[str, Any]:
    """One platform's numbers, each kept apart (the brief's scorecard rules).

    The denominator is the platform's commands in this inventory (``inventoried``), not everything the
    platform has: research coverage is reported beside it. Menu coverage counts every platform command
    the inventory places, grayed out or not; functional parity counts only verified ones; a command that
    is built but unverified is never counted as supported.
    """
    if platform not in PLATFORMS:
        raise ValueError("unknown platform")
    rows = [r for r in commands() if r["platform"] == platform]
    native = [r for r in rows if r["native"] is not None]
    states = Counter(r["kf"]["state"] for r in rows)
    by_conf = Counter(r["native"]["confidence"] for r in native)
    named = [r for r in native if r["kf"]["state"] != "native_missing"]
    return {
        "platform": platform,
        "inventoried": len(native),
        "states": {s: states.get(s, 0) for s in STORED_STATES},
        "functional_parity": {"verified": states.get("native_full", 0), "of": len(native)},
        "built_unverified": states.get("unverified", 0),
        "terminology_differences": sum(1 for r in named if "label" in r["kf"]),
        "research_confidence": {c: by_conf.get(c, 0) for c in CONFIDENCE},
        "exclusive": states.get("exclusive", 0),
        "gaps": len({r["kf"]["gap"] for r in native if r["kf"]["state"] == "native_missing"}),
    }


def listing() -> dict[str, Any]:
    """The whole inventory with each platform's scorecard: what a screen or report reads."""
    return {"schema": SCHEMA, "states": {k: {"letter": v[0], "text": v[1]} for k, v in STATES.items()},
            "commands": list(commands()), "scorecards": [scorecard(p) for p in PLATFORMS], "gaps": gaps()}


def docs_table() -> str:
    """docs/native-commands.md's generated part: each platform's scorecard, every number kept apart."""
    head = ("| Platform | Commands inventoried | Supported (verified) | Partly | Built, not verified | "
            "Not yet (grayed out) | Needs a connection | Exclusive | Name differs | Gaps | Research: documented / inferred / hands-on |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|\n")
    rows = []
    for p in PLATFORMS:
        c = scorecard(p)
        s, r = c["states"], c["research_confidence"]
        rows.append(f"| {PLATFORMS[p]} | {c['inventoried']} | {s['native_full']} | {s['native_partial']} | {s['unverified']} | "
                    f"{s['native_missing']} | {s['cloud']} | {s['exclusive']} | {c['terminology_differences']} | {c['gaps']} | "
                    f"{r['documented']} / {r['inferred']} / {r['hands_on']} |")
    note = ("\nThe state columns count every record, including KratosForge's own extras and connected commands with "
            "no platform command behind them; Commands inventoried counts only the platform's own commands.\n")
    return head + "\n".join(rows) + "\n" + note
