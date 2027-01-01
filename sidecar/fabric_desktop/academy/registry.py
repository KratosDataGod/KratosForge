"""Academy certification registry (ACD-001): each certification's published objectives, read and checked.

A certification is a content pack under ``packs/<id>/``: ``pack.json`` (schema ``kratosforge/academy-pack@1``)
and ``certification.json`` (schema ``kratosforge/academy-certification@1``), which holds the vendor's
objective hierarchy word for word (domains with their published weight ranges, skill areas, objectives)
and, for each objective, what Academy plans or has for it: the competency in plain words, whether it can
only be shown on the certification's platform, the best verification class this PC can give, exercises,
capstones, extras (material beyond the exam bullets, never counted as coverage), Learn lessons, planned questions, validators, documentation links, coverage-gap records and status.

A pack may declare ``knowledge_weights`` in ``pack.json`` (``{domain id: weight}``, one for every domain, each
within that domain's published range, such as the range's middle): readiness then weights its overall knowledge
estimate by them (WR-894). A pack without it shows no overall estimate.

A pack names its platform (``pack.json`` ``platform``: ``fabric`` or ``databricks``, see ``PLATFORMS``). The
platform decides the objective flag that says only the platform can show it (``fabric_required``,
``databricks_required``), the validator that checks the platform (``fabric_check``, ``databricks_check``), the
one class only the platform gives (FABRIC VERIFIED, DATABRICKS VERIFIED) and whose documentation counts.

``source.snapshot_sha256`` is the hash of the published part only (``snapshot()``), so a change to the
vendor's list can't slip in unnoticed: editing an objective's words without updating the hash is a
problem, and the study guide check (ACD-020) compares the live page with the same hash.

Content is data. Nothing here runs code, reads the network or writes anything. ``problems()`` lists
everything wrong with the bundled packs; CI fails while it has any (tests/test_academy_registry.py).
No published objective may be left out, and an objective that needs the platform must say why in a gap record.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from ..learn import content as learn_content
from . import errors

PACK_SCHEMA = "kratosforge/academy-pack@1"
CERT_SCHEMA = "kratosforge/academy-certification@1"
ROOT = Path(__file__).resolve().parent / "packs"

# What differs by platform. ``engines`` are names a result that didn't run on the platform may not claim.
PLATFORMS: dict[str, dict[str, Any]] = {
    "fabric": {"name": "Fabric", "vendor": "Microsoft", "vendors": "Microsoft's", "required": "fabric_required", "check": "fabric_check",
               "verified": "fabric_verified", "label": "FABRIC VERIFIED", "adapter": "fabric",
               "doc_hosts": ("learn.microsoft.com",),
               "engines": re.compile(r"\b(Fabric Spark|Spark pool|Fabric Warehouse|Warehouse engine|Fabric SQL|"
                                     r"SQL analytics endpoint)\b", re.I)},
    "databricks": {"name": "Databricks", "vendor": "Databricks", "vendors": "Databricks'", "required": "databricks_required",
                   "check": "databricks_check", "verified": "databricks_verified", "label": "DATABRICKS VERIFIED",
                   "adapter": "databricks", "doc_hosts": ("docs.databricks.com", "www.databricks.com"),
                   "engines": re.compile(r"\b(Databricks Runtime|DBR|Photon|Databricks Spark|SQL warehouse|"
                                         r"serverless compute|Databricks cluster)\b", re.I)},
}
DEFAULT_PLATFORM = "fabric"
# Verification classes (docs/academy/architecture.md). A local exercise can reach any but the platform's own.
LOCAL_CLASSES = ("local_verified", "simulated", "knowledge_only")
CLASSES = (*LOCAL_CLASSES, *(p["verified"] for p in PLATFORMS.values()))
VALIDATORS = ("result_matches", "schema_matches", "data_quality", "delta_table", "notebook_ran", "pipeline_outcome",
              "config_matches", "artifact_present", "faster_than", "assessment", "unchanged", "idempotent",
              "job_graph", "grants", "bundle_resolves", "plan_shows", *(p["check"] for p in PLATFORMS.values()))
STATUSES = ("planned", "in_progress", "covered", "retired")
PACK_STATUSES = ("planned", "draft", "live", "retired")
# A planned pack is a certification's objectives and Academy's plan for them, with no exercises yet. Learners
# never see it (academy_catalog leaves it out); its objectives may have no exercises or validators so far.
PLANNED = "planned"
CREDENTIAL_TYPES = ("certification", "applied_skills", "fundamentals")
LIFECYCLES = ("active", "retiring", "retired")
RENEWALS = ("yearly_assessment", "none")

_PACK_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_EXERCISE = re.compile(r"^E\d{2,3}$")
_CAPSTONE = re.compile(r"^C\d$")
_GAP = re.compile(r"^G-\d{2}$")
_SHARED = re.compile(r"^(?P<pack>[a-z0-9][a-z0-9-]{1,40}):(?P<objective>[0-9][0-9.]*)$")


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


# Fill-in templates a pack ships (WR-882 ``templates`` ids): packs/<pack>/templates/<Tid>/template.json and the
# text files it lists. Content only: nothing runs, and the screen shows them as documents to fill in. The
# data-prep templates ship as Forge Blocks instead, so an exercise may name those without a pack folder.
TEMPLATE_SCHEMA = "kratosforge/academy-template@1"
TEMPLATES = "templates"
TEMPLATE_LABEL = "Native local: "   # then what it is: "a checklist", "TMDL files you copy into a Power BI project"
MAX_TEMPLATE_LABEL = 100
FORGE_TEMPLATES = tuple(f"T{n}" for n in range(23, 37))
MAX_TEMPLATE_FILES = 20
MAX_TEMPLATE_BYTES = 256 * 1024
_TEMPLATE_ID = re.compile(r"T\d{2}")


def template_ids(pack_folder: Path) -> set[str]:
    """The template ids a pack folder ships (folders under templates/ that hold a template.json)."""
    base = pack_folder / TEMPLATES
    if not base.is_dir() or base.is_symlink():
        return set()
    return {d.name for d in base.iterdir() if _TEMPLATE_ID.fullmatch(d.name) and (d / "template.json").is_file()}


def _template_problems(pid: str, pack_folder: Path, cert: dict[str, Any]) -> list[str]:
    """What's wrong with a pack's templates/, in words."""
    base = pack_folder / TEMPLATES
    if not base.exists():
        return []
    if base.is_symlink() or not base.is_dir():
        return [f"{pid}: templates/ is a folder, not a link"]
    plat = PLATFORMS[cert.get("platform", DEFAULT_PLATFORM)]
    known = {o["id"] for o in objectives(cert)}
    out: list[str] = []
    for d in sorted(base.iterdir()):
        where = f"{pid} template {d.name}"
        if d.is_symlink() or not d.is_dir() or not _TEMPLATE_ID.fullmatch(d.name):
            out.append(f"{where}: templates/ holds only folders named by template id, like T37")
            continue
        try:
            t = _read_json(d / "template.json")
        except (OSError, ValueError) as exc:
            out.append(f"{where}: template.json can't be read ({str(exc)[:120]})")
            continue
        if not isinstance(t, dict):
            out.append(f"{where}: template.json is an object")
            continue
        if t.get("schema") != TEMPLATE_SCHEMA:
            out.append(f"{where}: schema is {TEMPLATE_SCHEMA}")
        if t.get("id") != d.name:
            out.append(f"{where}: id {t.get('id')} doesn't match its folder")
        if not isinstance(t.get("title"), str) or not t["title"].strip():
            out.append(f"{where}: needs a title")
        label = t.get("label")
        if not isinstance(label, str) or not label.startswith(TEMPLATE_LABEL) or not label[len(TEMPLATE_LABEL):].strip() \
                or len(label) > MAX_TEMPLATE_LABEL or "VERIFIED" in label.upper():
            out.append(f"{where}: label is \"{TEMPLATE_LABEL}\" and then what it is, like a checklist")
        objs = t.get("objectives")
        if not isinstance(objs, list) or not objs or not all(isinstance(o, str) for o in objs):
            out.append(f"{where}: objectives lists objective ids")
        else:
            out += [f"{where}: objective {o} isn't in the certification" for o in objs if o not in known]
        src = t.get("sources")
        if not isinstance(src, list) or not src or not all(_doc_ok(u, plat) for u in src):
            out.append(f"{where}: sources lists {', '.join(plat['doc_hosts'])} pages")
        files = t.get("files")
        if not isinstance(files, list) or not files or not all(isinstance(f, str) for f in files) \
                or len(set(files)) != len(files) or len(files) > MAX_TEMPLATE_FILES:
            out.append(f"{where}: files lists 1 to {MAX_TEMPLATE_FILES} paths in its folder, each once")
            continue
        listed: set[Path] = set()
        for f in files:
            parts = f.replace("\\", "/").split("/")
            if f.startswith("/") or ":" in f or any(p in ("", ".", "..") for p in parts):
                out.append(f"{where}: file {f!r} is a path inside its folder")
                continue
            path, step = d.joinpath(*parts), d
            linked = False
            for p in parts:
                step = step / p
                linked = linked or step.is_symlink()
            if linked:
                out.append(f"{where}: file {f} is reached through a link")
            elif not path.is_file():
                out.append(f"{where}: file {f} is missing")
            elif path.stat().st_size > MAX_TEMPLATE_BYTES:
                out.append(f"{where}: file {f} is over {MAX_TEMPLATE_BYTES // 1024} KB")
            else:
                try:
                    path.read_bytes().decode("utf-8")
                except UnicodeDecodeError:
                    out.append(f"{where}: file {f} isn't UTF-8 text")
            listed.add(path)
        extra = [p for p in d.rglob("*") if (p.is_file() or p.is_symlink()) and p.name != "template.json"
                 and p not in listed][:5]
        out += [f"{where}: {p.relative_to(d).as_posix()} isn't listed in files" for p in extra]
    return out


def pack_ids(root: Path = ROOT) -> list[str]:
    """Every pack's id, sorted."""
    return sorted(p.name for p in root.iterdir() if p.is_dir() and (p / "pack.json").is_file())


def learner_pack_ids(root: Path = ROOT) -> list[str]:
    """The packs a learner can see: every pack but planned ones (objectives only, nothing to practise yet)."""
    return [pid for pid in pack_ids(root) if pack(pid, root).get("status") != PLANNED]


def pack(pack_id: str, root: Path = ROOT) -> dict[str, Any]:
    if not _PACK_ID.fullmatch(str(pack_id)) or not (root / pack_id / "pack.json").is_file():
        raise ValueError(f"Not a certification pack: {str(pack_id)[:80]}")
    return dict(_read_json(root / pack_id / "pack.json"))


def learner_pack(pack_id: str, root: Path = ROOT) -> dict[str, Any]:
    """A pack a learner can open; a planned pack (or an unknown one) raises."""
    p = pack(pack_id, root)
    if p.get("status") == PLANNED:
        raise ValueError(f"{pack_id} is planned: its objectives are listed, but there is nothing to practise yet")
    return p


def certification(pack_id: str, root: Path = ROOT) -> dict[str, Any]:
    """A pack's certification: the published hierarchy and Academy's plan for each objective, with the
    pack's ``platform`` added."""
    p = pack(pack_id, root)
    path = root / pack_id / p["certification"]
    try:
        cert = _read_json(path)
    except (OSError, ValueError) as exc:   # damaged on disk after install: said plainly, the reason logged
        raise errors.damaged(path, exc, "This certification's") from exc
    return {**cert, "platform": p.get("platform", DEFAULT_PLATFORM)}


def platform(cert_or_pack: dict[str, Any]) -> dict[str, Any]:
    """The ``PLATFORMS`` entry for a certification or pack; unknown platforms raise."""
    name = cert_or_pack.get("platform", DEFAULT_PLATFORM)
    if name not in PLATFORMS:
        raise ValueError(f"Unknown platform {name}")
    return PLATFORMS[name]


def required(o: dict[str, Any], plat: dict[str, Any]) -> bool:
    """Whether only the platform can show this objective (its ``fabric_required`` or ``databricks_required``)."""
    return o.get(plat["required"]) is True


def _groups(d: dict[str, Any]) -> list[dict[str, Any]]:
    """A domain's objective groups: its skill areas, or, for a guide that lists objectives straight under
    each section (Databricks), the domain itself, so objective ids stay the guide's own (``2.3``)."""
    if "objectives" in d and "skills" not in d:
        return [{"id": d.get("id"), "objectives": d.get("objectives"), "_flat": True}]
    return list(d.get("skills") or [])


def objectives(cert: dict[str, Any]) -> list[dict[str, Any]]:
    """Every objective in published order, each with its ``domain`` and ``skill`` ids added (``skill`` is the
    domain's id when the guide has no skill areas)."""
    return [{**o, "domain": d["id"], "skill": s["id"]}
            for d in cert.get("domains") or [] for s in _groups(d) for o in s.get("objectives") or []]


def objective(cert: dict[str, Any], objective_id: str) -> dict[str, Any]:
    for o in objectives(cert):
        if o["id"] == objective_id:
            return o
    raise ValueError(f"{cert.get('id')} has no objective {objective_id}")


def snapshot(cert: dict[str, Any]) -> str:
    """SHA-256 of what the vendor publishes, one line per entry: domain titles and weight ranges, skill
    area titles, objective ids and words. Academy's own fields don't change it."""
    lines = []
    for d in cert.get("domains") or []:
        w = d.get("weight") or {}
        lines.append(f"D|{d.get('id')}|{d.get('title')}|{w.get('min')}-{w.get('max')}")
        for s in _groups(d):
            if not s.get("_flat"):
                lines.append(f"S|{s.get('id')}|{s.get('title')}")
            lines += [f"O|{o.get('id')}|{o.get('text')}" for o in s.get("objectives") or []]
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def coverage(cert: dict[str, Any]) -> dict[str, Any]:
    """Counts for the coverage summary: objectives, by best local class, needing Fabric, with exercises."""
    objs, plat = objectives(cert), platform(cert)
    by_class = {c: sum(o.get("best_local") == c for o in objs) for c in LOCAL_CLASSES}
    need = sum(required(o, plat) for o in objs)
    return {"objectives": len(objs), "with_exercises": sum(bool(o.get("exercises")) for o in objs),
            "best_local": by_class, plat["required"]: need, "platform_required": need,
            "gaps": len(cert.get("gaps") or []), "status": {s: sum(o.get("status") == s for o in objs) for s in STATUSES}}


def _doc_ok(link: Any, plat: dict[str, Any]) -> bool:
    m = re.fullmatch(r"^https://([^/]+)/\S+$", str(link))
    return bool(m and m.group(1) in plat["doc_hosts"])


def _lesson_ids() -> set[str]:
    root = learn_content.ROOT
    return {p.name for p in root.iterdir() if p.is_dir() and learn_content.is_id(p.name)}


def _objective_problems(o: dict[str, Any], where: str, gap_ids: set[str], lessons: set[str],
                        plat: dict[str, Any], planned: bool = False) -> list[str]:
    req, check, name = plat["required"], plat["check"], plat["name"]
    out = [f"{where}: needs {f}" for f in ("text", "competency", "best_local", "status") if not o.get(f)]
    if o.get("best_local") and o["best_local"] not in LOCAL_CLASSES:
        out.append(f"{where}: best_local is one of {', '.join(LOCAL_CLASSES)} ({plat['label']} never runs on this PC)")
    if o.get("status") and o["status"] not in STATUSES:
        out.append(f"{where}: status is one of {', '.join(STATUSES)}")
    if not isinstance(o.get(req), bool):
        out.append(f"{where}: {req} is true or false")
    out += [f"{where}: {p['required']} belongs to another platform's packs" for p in PLATFORMS.values()
            if p is not plat and p["required"] in o]
    if planned and o.get("status") != "planned":
        out.append(f"{where}: in a planned pack every objective's status is planned")
    if not o.get("exercises") and not planned:
        out.append(f"{where}: needs at least one exercise; a published objective is never left out")
    out += [f"{where}: {e!r} isn't an exercise id like E01" for e in o.get("exercises") or [] if not _EXERCISE.fullmatch(str(e))]
    out += [f"{where}: {c!r} isn't a capstone id like C1" for c in o.get("capstones") or [] if not _CAPSTONE.fullmatch(str(c))]
    # extras: professional material beyond the exam bullets that relates to this objective; never counted as coverage
    out += [f"{where}: {e!r} in extras isn't an exercise id like E01" for e in o.get("extras") or [] if not _EXERCISE.fullmatch(str(e))]
    out += [f"{where}: {e} is in both exercises and extras" for e in set(o.get("extras") or []) & set(o.get("exercises") or [])]
    out += [f"{where}: unknown Learn lesson {m}" for m in o.get("lessons") or [] if m not in lessons]
    out += [f"{where}: unknown validator {v}" for v in o.get("validation") or [] if v not in VALIDATORS]
    out += [f"{where}: {v} checks another platform" for v in o.get("validation") or []
            if v in {p["check"] for p in PLATFORMS.values()} and v != check]
    if not o.get("validation") and not planned:
        out.append(f"{where}: needs the validators that will check it")
    if not isinstance(o.get("questions_planned"), int) or o["questions_planned"] < 1:
        out.append(f"{where}: questions_planned is a whole number from 1")
    if not o.get("docs"):
        out.append(f"{where}: needs at least one documentation link")
    out += [f"{where}: docs link {d} isn't the vendor's documentation" for d in o.get("docs") or [] if not _doc_ok(d, plat)]
    out += [f"{where}: unknown gap record {g}" for g in o.get("gaps") or [] if g not in gap_ids]
    shared = o.get("shared", [])
    if not isinstance(shared, list) or any(not _SHARED.fullmatch(str(x)) for x in shared):
        out.append(f"{where}: shared lists the same competency in other packs, like dp-700:1.3.1")
    if o.get(req) is True and not o.get("gaps"):
        out.append(f"{where}: needs {name}, so it needs a gap record saying what this PC can't show")
    if o.get(req) is False and o.get("gaps"):
        out.append(f"{where}: has gap records but {req} is false")
    if o.get(req) is True and not planned and check not in (o.get("validation") or []):
        out.append(f"{where}: needs {name}, so its validation includes {check}")
    return out


def _catalog_problems(pid: str, cert: dict[str, Any]) -> list[str]:
    """The catalog fields (all optional, so older packs still load): credential, type, lifecycle, renewal,
    the day a person last checked the live study guide and Academy's own hours estimate."""
    out: list[str] = []
    if "credential" in cert and not (isinstance(cert["credential"], str) and cert["credential"].strip()):
        out.append(f"{pid}: credential is the certification's name")
    if "credential_type" in cert and cert["credential_type"] not in CREDENTIAL_TYPES:
        out.append(f"{pid}: credential_type is one of {', '.join(CREDENTIAL_TYPES)}")
    if "lifecycle" in cert:
        lc = cert["lifecycle"] if isinstance(cert["lifecycle"], dict) else {}
        if lc.get("state") not in LIFECYCLES:
            out.append(f"{pid}: lifecycle.state is one of {', '.join(LIFECYCLES)}")
        if lc.get("state") in ("retiring", "retired") and not _DATE.fullmatch(str(lc.get("date") or "")):
            out.append(f"{pid}: a retiring or retired certification gives lifecycle.date (YYYY-MM-DD)")
    if "renewal" in cert and cert["renewal"] not in RENEWALS:
        out.append(f"{pid}: renewal is one of {', '.join(RENEWALS)}")
    if "verified_on" in cert and not _DATE.fullmatch(str(cert["verified_on"])):
        out.append(f"{pid}: verified_on is YYYY-MM-DD")
    if "hours_estimate" in cert:
        h = cert["hours_estimate"] if isinstance(cert["hours_estimate"], dict) else {}
        if not (isinstance(h.get("low"), int) and isinstance(h.get("high"), int) and 0 < h["low"] <= h["high"]):
            out.append(f"{pid}: hours_estimate is a low and high whole number of hours, low first")
        elif not h.get("note"):
            out.append(f"{pid}: hours_estimate.note says it is KratosForge's estimate, not the vendor's")
    return out


def _shared_problems(certs: dict[str, dict[str, Any]]) -> list[str]:
    """Every ``shared`` link names an objective that exists in another pack."""
    ids = {pid: {o["id"] for o in objectives(c)} for pid, c in certs.items()}
    out: list[str] = []
    for pid, cert in certs.items():
        for o in objectives(cert):
            for link in o.get("shared") or []:
                m = _SHARED.fullmatch(str(link))
                if not m:
                    continue
                if m["pack"] == pid:
                    out.append(f"{pid} {o['id']}: shared names another pack's objective, not its own")
                elif m["objective"] not in ids.get(m["pack"], set()):
                    out.append(f"{pid} {o['id']}: shared names {link}, which doesn't exist")
    return out


def shared(pack_id: str, objective_id: str, root: Path = ROOT) -> list[str]:
    """The same competency in other packs, both ways: links this objective names and links naming it."""
    me = f"{pack_id}:{objective_id}"
    out: set[str] = set(objective(certification(pack_id, root), objective_id).get("shared") or [])
    for pid in pack_ids(root):
        if pid == pack_id:
            continue
        for o in objectives(certification(pid, root)):
            if me in (o.get("shared") or []):
                out.add(f"{pid}:{o['id']}")
    return sorted(out)


def _cert_problems(pid: str, cert: dict[str, Any], planned: bool = False) -> list[str]:
    out: list[str] = []
    try:
        plat = platform(cert)
    except ValueError as exc:
        return [f"{pid}: {exc}; a pack's platform is one of {', '.join(PLATFORMS)}"]
    if cert.get("schema") != CERT_SCHEMA:
        out.append(f"{pid}: certification schema is {CERT_SCHEMA}")
    if cert.get("id") != pid:
        out.append(f"{pid}: certification id {cert.get('id')} doesn't match its pack")
    for f in ("title", "vendor", "version", "reviewed", "domains"):
        if not cert.get(f):
            out.append(f"{pid}: certification needs {f}")
    if cert.get("reviewed") and not _DATE.fullmatch(str(cert["reviewed"])):
        out.append(f"{pid}: reviewed is YYYY-MM-DD")
    src = cert.get("source") or {}
    if not _doc_ok(src.get("url"), plat):
        out.append(f"{pid}: source.url is the vendor's study guide")
    if not _DATE.fullmatch(str(src.get("read") or "")):
        out.append(f"{pid}: source.read is the date the study guide was read (YYYY-MM-DD)")
    if src.get("effective") is None and not src.get("effective_note"):
        out.append(f"{pid}: with no effective date, source.effective_note says why")
    if src.get("snapshot_sha256") != snapshot(cert):
        out.append(f"{pid}: the published objectives changed; check them against the study guide, then set "
                   f"source.snapshot_sha256 to {snapshot(cert)}")
    gaps = cert.get("gaps") or []
    gap_ids = [g.get("id") for g in gaps]
    out += [f"{pid}: gap id {g} is like G-01" for g in gap_ids if not _GAP.fullmatch(str(g))]
    out += [f"{pid}: gap {g} is listed twice" for g in sorted({g for g in gap_ids if gap_ids.count(g) > 1})]
    for g in gaps:
        out += [f"{pid} {g.get('id')}: needs {f}" for f in ("title", "why", "closes_with", "objectives") if not g.get(f)]
    lessons = _lesson_ids()
    seen: set[str] = set()
    mins = maxes = 0
    for dn, d in enumerate(cert.get("domains") or [], 1):
        if d.get("id") != str(dn):
            out.append(f"{pid}: domain {dn} has id {d.get('id')}")
        w = d.get("weight") or {}
        if not (isinstance(w.get("min"), int) and isinstance(w.get("max"), int) and 0 < w["min"] <= w["max"] <= 100):
            out.append(f"{pid} domain {d.get('id')}: weight is the published range, whole percents, min to max")
        else:
            mins, maxes = mins + w["min"], maxes + w["max"]
        if not d.get("title") or not (d.get("skills") or d.get("objectives")):
            out.append(f"{pid} domain {d.get('id')}: needs a title and skill areas (or objectives, if the guide has no skill areas)")
        if "skills" in d and "objectives" in d:
            out.append(f"{pid} domain {d.get('id')}: has skill areas or objectives, not both")
        for sn, s in enumerate(_groups(d), 1):
            if s.get("_flat"):
                pass
            elif s.get("id") != f"{d.get('id')}.{sn}":
                out.append(f"{pid}: skill area {d.get('id')}.{sn} has id {s.get('id')}")
            if not s.get("_flat") and (not s.get("title") or not s.get("objectives")):
                out.append(f"{pid} skill area {s.get('id')}: needs a title and objectives")
            for on, o in enumerate(s.get("objectives") or [], 1):
                oid = f"{s.get('id')}.{on}"
                if o.get("id") != oid:
                    out.append(f"{pid}: objective {oid} has id {o.get('id')}")
                seen.add(str(o.get("id")))
                out += _objective_problems(o, f"{pid} {o.get('id')}", set(gap_ids), lessons, plat, planned)
    out += _catalog_problems(pid, cert)
    if cert.get("domains") and not mins <= 100 <= maxes:
        out.append(f"{pid}: the domains' weight ranges ({mins}-{maxes}%) can't add up to 100%")
    for g in gaps:
        listed = set(g.get("objectives") or [])
        out += [f"{pid} {g.get('id')}: unknown objective {o}" for o in sorted(listed - seen)]
        named_by = {o["id"] for o in objectives(cert) if g.get("id") in (o.get("gaps") or [])}
        out += [f"{pid} {g.get('id')}: objective {o} doesn't name this gap" for o in sorted(listed & seen - named_by)]
        out += [f"{pid} {g.get('id')}: objective {o} names this gap but the gap doesn't list it" for o in sorted(named_by - listed)]
    return out


def _weight_problems(pid: str, weights: Any, cert: dict[str, Any]) -> list[str]:
    """What's wrong with a pack's ``knowledge_weights``: one positive number per domain, inside its published range."""
    domains = {str(d.get("id")): d["weight"] if isinstance(d.get("weight"), dict) else {}
               for d in cert.get("domains") or [] if isinstance(d, dict)}
    if not isinstance(weights, dict) or set(map(str, weights)) != set(domains):
        return [f"{pid}: knowledge_weights gives one weight for each domain ({', '.join(sorted(domains))})"]
    out = []
    for d, w in weights.items():
        lo, hi = domains[str(d)].get("min"), domains[str(d)].get("max")
        if not isinstance(w, (int, float)) or isinstance(w, bool) or w <= 0:
            out.append(f"{pid}: knowledge_weights for domain {d} is a positive number")
        elif isinstance(lo, (int, float)) and isinstance(hi, (int, float)) and not lo <= w <= hi:
            out.append(f"{pid}: knowledge_weights for domain {d} is {w:g}; the study guide gives {lo:g}-{hi:g}%")
    return out


def problems(root: Path = ROOT) -> list[str]:
    """Everything wrong with the packs under ``root``, in words; empty when they can ship."""
    out: list[str] = []
    certs: dict[str, dict[str, Any]] = {}
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        pid = folder.name
        if not _PACK_ID.fullmatch(pid):
            out.append(f"{pid}: a pack folder is named by its id, like dp-700")
            continue
        try:
            p = _read_json(folder / "pack.json")
        except (OSError, ValueError) as exc:
            out.append(f"{pid}: pack.json can't be read ({exc})")
            continue
        if p.get("schema") != PACK_SCHEMA:
            out.append(f"{pid}: pack schema is {PACK_SCHEMA}")
        if p.get("id") != pid:
            out.append(f"{pid}: pack id {p.get('id')} doesn't match its folder")
        if p.get("status") not in PACK_STATUSES:
            out.append(f"{pid}: pack status is one of {', '.join(PACK_STATUSES)}")
        if p.get("platform") not in PLATFORMS:
            out.append(f"{pid}: pack platform is one of {', '.join(PLATFORMS)}")
        name = p.get("certification")
        if not isinstance(name, str) or "/" in name or "\\" in name or ".." in name or not (folder / name).is_file():
            out.append(f"{pid}: certification names a file in the pack's folder")
            continue
        try:
            cert = {**_read_json(folder / name), "platform": p.get("platform", DEFAULT_PLATFORM)}
        except (OSError, ValueError) as exc:
            out.append(f"{pid}: {name} can't be read ({exc})")
            continue
        certs[pid] = cert
        out += _cert_problems(pid, cert, planned=p.get("status") == PLANNED)
        if "knowledge_weights" in p:
            out += _weight_problems(pid, p["knowledge_weights"], cert)
        out += _template_problems(pid, folder, cert)
    return out + _shared_problems(certs)
