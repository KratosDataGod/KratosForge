"""A project's place in the data mesh: its domain, its data products, its links to other teams.

    project.toml                     the project's name, domain, subdomain and team
    metadata/products/<name>.toml    a data product: which entities other teams may read (its ports), and
                                     optionally its [promise] to readers (fresh by when, how few rows rejected)
    metadata/links/<alias>.toml      a link to another team's product port, read with [source] link, with the
                                     product versions it accepts ("2", "2-3" or "2+")

Layers can live in different workspaces by designation (``workspace = "ingest"`` in layers.toml;
the workspaces are in environments.toml). Entities can carry starter catalog text in [catalog],
which the platform's catalog can add to or override without a pull request.

All of it is optional: a project without these files works exactly as before.
"""

from __future__ import annotations

import datetime as dt
import logging
import math
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..jsonfile import write_text
from ..redact import one_line
from . import lineage_push

if TYPE_CHECKING:
    from .project import Project

_log = logging.getLogger(__name__)

PROJECT_FILE = "project.toml"
FORMAT = 2
DESIGNATIONS = ("ingest", "product", "serve", "sandbox")
DESIGNATION_LABELS = {"ingest": "Ingest", "product": "Product", "serve": "Serve", "sandbox": "Sandbox"}
ACCESS = ("public", "domain", "private")
STATUS = ("draft", "published", "deprecated")
CLASSIFICATIONS = ("public", "internal", "confidential", "restricted")
ENVIRONMENTS = ("dev", "test", "prod")
# A name is also a file's name (metadata/products/<name>.toml), so not one Windows keeps for a
# device: con.toml opens the console there, not a file.
_NAME = re.compile(r"^(?!(?:con|prn|aux|nul|com\d|lpt\d)\Z)[a-z][a-z0-9_]{0,60}$")
_PROJECT = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,63}$")
_ACCEPTS = re.compile(r"^(\d+)(?:\s*-\s*(\d+)|(\+))?$")
_TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
# What a product's [promise] may say, and where it applies when it doesn't say: Prod, what readers read.
PROMISE_KEYS = ("within_hours", "by", "max_rejected_pct", "envs")
PROMISE_ENVS = ["prod"]
_TOML_LIMIT = "it holds a number too long or lists or tables nested too deep to read"  # as project.TOML_LIMIT


def parse_accepts(value: Any) -> tuple[int, int | None]:
    """A link's ``accepts``: "2" (that version), "2-3" (a range) or "2+" (that version or later), as
    (lowest, highest), highest None for "or later". ValueError, in words a person can act on, otherwise."""
    text = str(value).strip()
    m = _ACCEPTS.fullmatch(text)
    if not m or isinstance(value, bool):
        raise ValueError(f"accepts is a version (\"2\"), a range (\"2-3\") or a version and later (\"2+\"), not {text!r}")
    low = int(m.group(1))
    high = None if m.group(3) else int(m.group(2) or low)
    if high is not None and high < low:
        raise ValueError(f"accepts {text!r} runs backwards: write the lower version first, like \"{high}-{low}\"")
    return low, high


def accepts_version(accepts: Any, version: Any) -> bool:
    """Whether a link that accepts ``accepts`` can read product ``version``. A link without accepts
    reads any version, as links did before versions were declared. A version that isn't a whole
    number can't be checked against a range, so it isn't accepted."""
    if accepts in (None, ""):
        return True
    low, high = parse_accepts(accepts)
    try:
        v = int(str(version).strip())
    except ValueError:
        return False
    return low <= v and (high is None or v <= high)


def product_promise(raw: Any) -> dict[str, Any] | None:
    """A product's promise as {within_hours, by, max_rejected_pct, envs}; None when it promises nothing.
    The save gate (promise_problems) checks the values, so this only shapes them."""
    if not isinstance(raw, dict) or not any(raw.get(k) not in (None, "") for k in PROMISE_KEYS[:3]):
        return None
    envs = raw.get("envs")
    return {"within_hours": raw.get("within_hours"), "by": raw.get("by") or None,
            "max_rejected_pct": raw.get("max_rejected_pct"),
            "envs": [str(e) for e in envs] if isinstance(envs, list) and envs else list(PROMISE_ENVS)}


def promise_problems(where: str, raw: Any) -> list[str]:
    """What's wrong with a product's [promise], for the save gate."""
    if raw is None:
        return []
    if not isinstance(raw, dict):
        return [f"{where}: [promise] must be a table, like within_hours = 24"]
    errors = []
    unknown = set(raw) - set(PROMISE_KEYS)
    if unknown:
        errors.append(f"{where}: [promise] doesn't know {', '.join(sorted(unknown))} (use {', '.join(PROMISE_KEYS)})")
    if not any(raw.get(k) not in (None, "") for k in PROMISE_KEYS[:3]):
        errors.append(f"{where}: [promise] needs within_hours, by or max_rejected_pct")
    wh = raw.get("within_hours")
    if wh is not None and (isinstance(wh, bool) or not isinstance(wh, (int, float)) or not math.isfinite(wh) or wh <= 0):
        errors.append(f"{where}: promise within_hours must be a number of hours above 0")
    by = raw.get("by")
    if by is not None and not (isinstance(by, str) and _TIME.fullmatch(by)):
        errors.append(f'{where}: promise by must be a time like "06:00"')
    pct = raw.get("max_rejected_pct")
    if pct is not None and (isinstance(pct, bool) or not isinstance(pct, (int, float)) or not math.isfinite(pct)
                            or not 0 <= pct < 100):
        errors.append(f"{where}: promise max_rejected_pct must be a percentage from 0 up to (not including) 100")
    envs = raw.get("envs")
    if envs is not None and (not isinstance(envs, list) or not envs or any(x not in ENVIRONMENTS for x in envs)):
        errors.append(f"{where}: promise envs must list some of {', '.join(ENVIRONMENTS)}")
    return errors


def describe_promise(p: dict[str, Any] | None) -> str:
    """A promise in words, like "every 24 h, by 06:00 each day, under 1 % rows rejected"."""
    if not p:
        return ""
    parts = []
    if p.get("within_hours"):
        parts.append(f"every {float(p['within_hours']):g} h")
    if p.get("by"):
        parts.append(f"by {p['by']} each day")
    if p.get("max_rejected_pct") is not None:
        parts.append(f"under {float(p['max_rejected_pct']):g} % rows rejected")
    return ", ".join(parts)


def promises(project: Project) -> dict[str, list[dict[str, Any]]]:
    """Each entity's promises to readers, from the products that publish it (drafts promise nothing, and
    neither does a promise the save gate would refuse): entity -> [{product, within_hours, by, max_rejected_pct, envs}]."""
    out: dict[str, list[dict[str, Any]]] = {}
    for p in project.products.values():
        if p.status == "draft" or p.spec.get("promise") is None:
            continue
        problems = promise_problems(f"products/{p.name}", p.spec.get("promise"))
        if problems:
            # A promise nobody can check (a file edited past the save gate) is left out, so it can't stop
            # the other incident checks; the save gate names it.
            _log.warning("Product %s's promise is left out of incident checks: %s", p.name, "; ".join(problems))
            continue
        promise = p.promise
        if not promise:
            continue
        for port in p.ports:
            entity = str(port.get("entity") or "")
            if entity and not any(x["product"] == p.name for x in out.get(entity, [])):
                out.setdefault(entity, []).append({"product": p.name, **promise})
    return out


# ---------- how each product is doing now (data mesh P5) ----------
# The team's incident check reports one line per product to the platform's catalog, so readers who can't
# see the team's incidents still see Red, Amber or Green in the Status view of Data mesh > Products. Only the kind of
# problem, the table and what the team last did go out: incident text, notes and people's names stay with the team.

STOPS_THE_LOAD = ("run_failed", "agent_offline")  # red
SLOWS_IT = ("late", "promise")  # amber
_STATUS_LABEL = {"run_failed": "Load failed", "agent_offline": "Agent offline", "late": "Late", "promise": "Promise broken"}
_ACTED = {"acknowledged": "Acknowledged by its team", "assigned": "Assigned in its team", "note": "Its team added a note",
          "reopened": "Reopened"}


def _incident_touches(product: Product, entities: set[str], inc: dict[str, Any]) -> bool:
    if inc.get("kind") == "agent_offline":
        return True  # no agent loads anything in that environment
    if inc.get("name") not in entities:
        return False
    if inc.get("kind") == "promise":
        return product.name in ((inc.get("evidence") or {}).get("products") or [])
    return True


def product_statuses(project: Project, incidents: list[dict[str, Any]], agents_live: bool = False) -> list[dict[str, Any]]:
    """Each published product's status from the environment's active incidents:
    [{product, status: red|amber|green, why, latest, latest_at}]. Drafts are left out. An agent offline
    stops the loads (red) only when no other agent in the environment is live (``agents_live``): a live one
    takes over its queued work, so then it's amber."""
    active = [i for i in incidents if i.get("state") in ("open", "acknowledged")]
    out = []
    for p in sorted(project.products.values(), key=lambda x: x.name):
        if p.status == "draft":
            continue
        entities = {str(x.get("entity") or "") for x in p.ports} - {""}
        stops = [k for k in STOPS_THE_LOAD if not (k == "agent_offline" and agents_live)]
        slows = [*SLOWS_IT, *(["agent_offline"] if agents_live else [])]
        red = [i for i in active if i.get("kind") in stops and _incident_touches(p, entities, i)]
        amber = [i for i in active if i.get("kind") in slows and _incident_touches(p, entities, i)]
        hit = red + amber
        reasons = []
        for i in hit:
            what = _STATUS_LABEL[i["kind"]]
            reasons.append(what if i["kind"] == "agent_offline" else f"{what}: {i.get('name')}")
        reasons = list(dict.fromkeys(reasons))
        why = "; ".join(reasons[:2]) + (f" and {len(reasons) - 2} more" if len(reasons) > 2 else "")
        acted = [e for i in hit for e in (i.get("events") or []) if e.get("what") in _ACTED and e.get("at")]
        last = max(acted, key=lambda e: str(e["at"]), default=None)
        out.append({"product": p.name, "status": "red" if red else "amber" if amber else "green", "why": why,
                    "latest": _ACTED[last["what"]] if last else "",
                    "latest_at": str(last["at"]) if last else ""})
    return out


@dataclass
class Product:
    name: str
    spec: dict
    path: Path

    @property
    def access(self) -> str:
        return self.spec.get("access", "private")

    @property
    def status(self) -> str:
        return self.spec.get("status", "draft")

    @property
    def ports(self) -> list[dict[str, str]]:
        return [p for p in self.spec.get("port", []) if isinstance(p, dict)]

    @property
    def promise(self) -> dict[str, Any] | None:
        """What the product promises its readers ([promise] in its file); None when it promises nothing."""
        return product_promise(self.spec.get("promise"))

    def summary(self) -> dict[str, Any]:
        s = self.spec
        return {"name": self.name, "title": s.get("title") or self.name.replace("_", " ").title(),
                "description": s.get("description", ""), "owner": s.get("owner", ""), "steward": s.get("steward", ""),
                "access": self.access,
                "status": self.status, "version": str(s.get("version", 1)), "deprecated_on": s.get("deprecated_on", ""),
                "ports": [{"name": p.get("name", ""), "entity": p.get("entity", "")} for p in self.ports],
                "classification": str(s.get("classification") or ""),
                "promise": self.promise, "path": str(self.path)}


@dataclass
class Link:
    alias: str
    spec: dict
    path: Path

    @property
    def product(self) -> str:
        return str(self.spec.get("product", ""))

    @property
    def port(self) -> str:
        return str(self.spec.get("port", ""))

    def reads(self, env: str) -> str:
        """Which environment of the producer this environment reads (Dev often reads Test or Prod)."""
        return str(self.spec.get("reads", {}).get(env, env))

    def location(self, env: str) -> str:
        """A table address pinned for this environment, used instead of asking the platform."""
        return str(self.spec.get("location", {}).get(env, {}).get("table", ""))

    @property
    def columns(self) -> dict[str, str]:
        return dict(self.spec.get("columns", {}))

    @property
    def accepts(self) -> str:
        """The product versions this link can read ("2", "2-3", "2+"); "" for any, as before versions."""
        value = self.spec.get("accepts")
        return "" if value is None else str(value).strip()

    def summary(self) -> dict[str, Any]:
        return {"alias": self.alias, "product": self.product, "port": self.port, "accepts": self.accepts,
                "reads": {env: self.reads(env) for env in ENVIRONMENTS},
                "pinned": {env: self.location(env) for env in ENVIRONMENTS if self.location(env)},
                "columns": self.columns, "description": self.spec.get("description", ""), "path": str(self.path)}


def _text_map(value: Any) -> bool:
    return isinstance(value, dict) and all(isinstance(v, str) for v in value.values())


def _shape_problem(spec: dict[str, Any], key: str) -> str | None:
    """Why a product or link file doesn't have the shape it is read in, or None. Checked where the file
    is read, so a hand edit such as reads = 0 is a load error instead of a crash wherever it is read."""
    if not isinstance(spec.get(key, ""), str):
        return f'{key} must be text, like {key} = "orders"'
    if key == "alias":  # a link
        if not _text_map(spec.get("reads", {})):
            return 'reads maps each of your environments to the product\'s, like dev = "test"'
        if not _text_map(spec.get("columns", {})):
            return 'columns maps each column to its type, like id = "int64"'
        location = spec.get("location", {})
        if not isinstance(location, dict) or not all(isinstance(v, dict) for v in location.values()):
            return "each pinned location must be a [location.<environment>] table"
    return None


def _project_problem(info: Any) -> str | None:
    """Why project.toml's [project] can't be read, or None."""
    if not isinstance(info, dict):
        return "[project] must be a table of settings"
    for f in ("name", "domain", "subdomain", "team", "description"):
        if not isinstance(info.get(f, ""), str):
            return f"[project] {f} must be text"
    contacts = info.get("contacts", [])
    if not isinstance(contacts, list) or not all(isinstance(c, str) for c in contacts):
        return '[project] contacts must be a list, like contacts = ["team@contoso.com"]'
    fmt = info.get("format", 1)
    if isinstance(fmt, bool) or not isinstance(fmt, int) or fmt < 1:
        return f"[project] format must be a whole number, like format = {FORMAT}"
    return None


def _load_dir(folder: Path, key: str) -> tuple[dict[str, tuple[dict, Path]], list[str]]:
    out: dict[str, tuple[dict, Path]] = {}
    errors: list[str] = []
    for p in sorted(folder.glob("*.toml")):
        try:
            spec = tomllib.loads(p.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as exc:
            errors.append(f"{folder.name}/{p.name}: not valid TOML ({exc})")
            continue
        except UnicodeDecodeError:
            errors.append(f"{folder.name}/{p.name} wasn't loaded, because it isn't UTF-8 text. "
                          "Save it as UTF-8, then reload.")
            continue
        except (ValueError, RecursionError):  # tomllib's own limits: a 5,000-digit number, deep nesting
            errors.append(f"{folder.name}/{p.name} wasn't loaded, because {_TOML_LIMIT}. Fix the file, then reload.")
            continue
        except OSError as exc:  # a folder named like a file, or one that can't be opened
            errors.append(f"{folder.name}/{p.name} wasn't loaded, because it can't be read "
                          f"({exc.strerror or type(exc).__name__}). Check the file, then reload.")
            continue
        if problem := _shape_problem(spec, key):
            errors.append(f"{folder.name}/{p.name} wasn't loaded, because {problem}. Fix the file, then reload.")
            continue
        name = spec.get(key) or p.stem
        if name != p.stem:
            errors.append(f"{folder.name}/{p.name}: file name must match its {key} ({one_line(name, 80)})")
        out[name] = (spec, p)
    return out, errors


def load(root: Path) -> tuple[dict[str, Any], dict[str, Product], dict[str, Link], list[str]]:
    root = Path(root)
    errors: list[str] = []
    info: dict[str, Any] = {}
    pf = root / PROJECT_FILE
    if pf.exists():
        try:
            info = tomllib.loads(pf.read_text(encoding="utf-8")).get("project", {})
        except tomllib.TOMLDecodeError as exc:
            errors.append(f"{PROJECT_FILE}: not valid TOML ({exc})")
        except UnicodeDecodeError:
            errors.append(f"{PROJECT_FILE} wasn't loaded, because it isn't UTF-8 text. Save it as UTF-8, then reload.")
        except (ValueError, RecursionError):
            errors.append(f"{PROJECT_FILE} wasn't loaded, because {_TOML_LIMIT}. Fix the file, then reload.")
        if problem := _project_problem(info):
            errors.append(f"{PROJECT_FILE} wasn't loaded, because {problem}. Fix the file, then reload.")
            info = {}
    products_raw, e1 = _load_dir(root / "metadata" / "products", "name")
    links_raw, e2 = _load_dir(root / "metadata" / "links", "alias")
    products = {n: Product(n, s, p) for n, (s, p) in products_raw.items()}
    links = {n: Link(n, s, p) for n, (s, p) in links_raw.items()}
    return info, products, links, errors + e1 + e2


def project_name(project: Project) -> str:
    """The project's name in the catalog: project.toml's name, else its folder's name."""
    name = str(project.info.get("name") or project.root.name).strip().lower().replace(" ", "-")
    return name or "project"


def identity(project: Project) -> dict[str, Any]:
    i = project.info
    return {"name": project_name(project), "domain": i.get("domain", ""), "subdomain": i.get("subdomain", ""),
            "team": i.get("team", ""), "description": i.get("description", ""),
            "contacts": list(i.get("contacts", [])), "upgraded": bool(i), "format": int(i.get("format", 1) or 1)}


def landing_readers(project: Project) -> dict[str, list[str]]:
    """Which landing zone sources the project reads, and the entities that read each:
    [source] landing = "sap/customer/*.csv" reads source sap."""
    out: dict[str, list[str]] = {}
    for e in project.entities.values():
        pattern = str(e.spec.get("source", {}).get("landing") or "").strip("/")
        if pattern:
            out.setdefault(pattern.split("/")[0], []).append(e.name)
    return {k: sorted(v) for k, v in sorted(out.items())}


def write_project_file(root: Path, fields: dict[str, Any]) -> Path:
    def q(v: Any) -> str:
        import json
        return json.dumps(v)

    lines = ["# This project's place in your organization: its domain and the team that owns it.",
             "# Domains come from your platform (Data mesh > Domains).", "", "[project]"]
    for key in ("name", "domain", "subdomain", "team", "description"):
        if fields.get(key):
            lines.append(f"{key} = {q(str(fields[key]))}")
    if fields.get("contacts"):
        lines.append(f"contacts = {q([str(c) for c in fields['contacts']])}")
    lines.append(f"format = {FORMAT}")
    path = Path(root) / PROJECT_FILE
    write_text(path, "\n".join(lines) + "\n")
    return path


def file_name(value: Any, what: str) -> str:
    """A product's name or a link's alias as its file is named (metadata/products/<name>.toml), or
    ValueError: nothing else may be joined to the folder, so ../ can't reach another file."""
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        raise ValueError(f"{value!r} isn't a {what}: lowercase letters, digits or _")
    return value


def product_name(value: Any) -> str:
    """A product's name as write_product saves it, or ValueError."""
    name = str(value or "").strip()
    if not _NAME.fullmatch(name):
        raise ValueError("A product name is lowercase letters, digits or _, like customer_360")
    return name


def link_alias(value: Any) -> str:
    """A link's alias as write_link saves it, or ValueError."""
    alias = str(value or "").strip()
    if not _NAME.fullmatch(alias):
        raise ValueError("A link's name is lowercase letters, digits or _, like sales_customer")
    return alias


def write_product(root: Path, p: dict[str, Any]) -> Path:
    import json
    name = product_name(p.get("name", ""))
    lines = ["# A data product: the tables (ports) other teams may read, and the promise that comes with them.",
             f"name = {json.dumps(name)}"]
    for key in ("title", "description", "owner", "steward", "access", "status", "deprecated_on", "classification"):
        if p.get(key):
            lines.append(f"{key} = {json.dumps(str(p[key]))}")
    lines.append(f"version = {int(p.get('version') or 1)}")
    promise = product_promise(p.get("promise"))
    if promise:
        lines += ["", "# What readers can count on. A broken promise opens an incident (Monitor > Incidents).", "[promise]"]
        if promise["within_hours"] not in (None, ""):
            lines.append(f"within_hours = {float(promise['within_hours']):g}")
        if promise["by"]:
            lines.append(f"by = {json.dumps(str(promise['by']))}")
        if promise["max_rejected_pct"] not in (None, ""):
            lines.append(f"max_rejected_pct = {float(promise['max_rejected_pct']):g}")
        if promise["envs"] != PROMISE_ENVS:
            lines.append(f"envs = {json.dumps([str(e) for e in promise['envs']])}")
    for port in p.get("ports", []):
        lines += ["", "[[port]]", f"name = {json.dumps(str(port.get('name', '')))}",
                  f"entity = {json.dumps(str(port.get('entity', '')))}"]
    path = Path(root) / "metadata" / "products" / f"{name}.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text(path, "\n".join(lines) + "\n")
    return path


def write_link(root: Path, l: dict[str, Any]) -> Path:
    import json
    alias = link_alias(l.get("alias", ""))
    lines = ["# A link to another team's data product. Entities read it with [source] link = \"<alias>\".",
             f"alias = {json.dumps(alias)}", f"product = {json.dumps(str(l.get('product', '')))}",
             f"port = {json.dumps(str(l.get('port', '')))}"]
    if str(l.get("accepts") or "").strip():
        lines.append(f"accepts = {json.dumps(str(l['accepts']).strip())}  # the product versions this link can read")
    if l.get("description"):
        lines.append(f"description = {json.dumps(str(l['description']))}")
    reads = {env: str(v) for env, v in (l.get("reads") or {}).items() if env in ENVIRONMENTS and v}
    if reads:
        lines += ["", "# Which environment of the product each of your environments reads.", "[reads]"]
        lines += [f"{env} = {json.dumps(v)}" for env, v in reads.items()]
    if l.get("columns"):
        lines += ["", "# The columns you rely on: the save gate checks entities against these.", "[columns]"]
        lines += [f"{c} = {json.dumps(str(t))}" for c, t in l["columns"].items()]
    for env, table in (l.get("pinned") or {}).items():
        if env in ENVIRONMENTS and table:
            lines += ["", f"[location.{env}]", f"table = {json.dumps(str(table))}"]
    path = Path(root) / "metadata" / "links" / f"{alias}.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text(path, "\n".join(lines) + "\n")
    return path


def entity_catalog(e: Any) -> dict[str, Any]:
    """The starter catalog text kept with the entity's code: [catalog] and [catalog.columns.<name>]."""
    c = e.spec.get("catalog", {}) if isinstance(e.spec.get("catalog"), dict) else {}
    cols = c.get("columns", {}) if isinstance(c.get("columns"), dict) else {}
    return {"description": c.get("description", ""), "tags": list(c.get("tags", [])),
            "classification": c.get("classification", ""), "terms": list(c.get("terms", [])),
            "steward": c.get("steward", ""), "columns": {k: dict(v) for k, v in cols.items() if isinstance(v, dict)}}


def products_of(project: Project, entity: str) -> list[dict[str, str]]:
    return [{"product": p.name, "port": port.get("name", "")} for p in project.products.values()
            for port in p.ports if port.get("entity") == entity]


def validate(project: Project) -> list[str]:
    """The save gate's mesh rules: product, link, designation and catalog files make sense."""
    errors = list(project.mesh_errors)
    info = project.info
    if info:
        name = str(info.get("name") or "")
        if name and not _PROJECT.fullmatch(name):
            errors.append(f"{PROJECT_FILE}: name {name!r} must be lowercase letters, digits, -, _ or .")
        if info.get("subdomain") and not info.get("domain"):
            errors.append(f"{PROJECT_FILE}: a subdomain needs its domain")
    for l in project.layers:
        if l.workspace and l.workspace not in DESIGNATIONS:
            errors.append(f"layer {l.name}: workspace must be one of {', '.join(DESIGNATIONS)}")
    for env in ENVIRONMENTS:
        for d in (project.environments.get(env, {}).get("workspaces") or {}):
            if d not in DESIGNATIONS:
                errors.append(f"environments.toml: {env} has an unknown workspace designation {d}")
        address = project.environments.get(env, {}).get("openlineage_url")
        if (why := lineage_push.check_url(address)) is not None:
            errors.append(f"environments.toml: {env} openlineage_url {why}")
    for p in project.products.values():
        where = f"products/{p.name}"
        if not _NAME.fullmatch(p.name):
            errors.append(f"{where}: name must be lowercase letters, digits or _")
        if p.access not in ACCESS:
            errors.append(f"{where}: access must be one of {', '.join(ACCESS)}")
        if p.status not in STATUS:
            errors.append(f"{where}: status must be one of {', '.join(STATUS)}")
        if not p.ports:
            errors.append(f"{where}: a product needs at least one [[port]]")
        if p.spec.get("classification") and p.spec["classification"] not in CLASSIFICATIONS:
            errors.append(f"{where}: classification must be one of {', '.join(CLASSIFICATIONS)}")
        seen = set()
        for port in p.ports:
            pn, ent = port.get("name", ""), port.get("entity", "")
            if not _NAME.fullmatch(str(pn)):
                errors.append(f"{where}: port name {pn!r} must be lowercase letters, digits or _")
            if pn in seen:
                errors.append(f"{where}: port {pn} is listed twice")
            seen.add(pn)
            if ent not in project.entities:
                errors.append(f"{where}: port {pn} names {ent or '?'}, which is not a managed entity")
        if p.status == "deprecated" and not p.spec.get("deprecated_on"):
            errors.append(f"{where}: a deprecated product needs deprecated_on, the date it stops")
        errors += promise_problems(where, p.spec.get("promise"))
    for link in project.links.values():
        where = f"links/{link.alias}"
        if not _NAME.fullmatch(link.alias):
            errors.append(f"{where}: name must be lowercase letters, digits or _")
        if "/" not in link.product or not link.port:
            errors.append(f"{where}: product is \"<project>/<product>\" and port names one of its ports")
        if link.accepts:
            try:
                parse_accepts(link.spec.get("accepts"))
            except ValueError as exc:
                errors.append(f"{where}: {exc}")
        for env, v in link.spec.get("reads", {}).items():
            if env not in ENVIRONMENTS or v not in ENVIRONMENTS:
                errors.append(f"{where}: reads maps your environment to the product's (dev, test or prod)")
        for env, loc in link.spec.get("location", {}).items():
            table = str((loc or {}).get("table", ""))
            if env not in ENVIRONMENTS or not table.startswith(("abfss://", "https://")):
                errors.append(f"{where}: location.{env} table must be a OneLake address (abfss://...)")
    for e in project.entities.values():
        link = e.spec.get("source", {}).get("link")
        if link is not None and link not in project.links:
            errors.append(f"{e.name}: reads link {link}, which isn't in metadata/links")
        cat = e.spec.get("catalog")
        if cat is None:
            continue
        if not isinstance(cat, dict):
            errors.append(f"{e.name}: catalog must be a [catalog] table")
            continue
        if cat.get("classification") and cat["classification"] not in CLASSIFICATIONS:
            errors.append(f"{e.name}: classification must be one of {', '.join(CLASSIFICATIONS)}")
        for col, meta in (cat.get("columns") or {}).items():
            if col not in e.columns and col not in e.derived and col not in e.hook_adds and col not in e.mode_columns():
                errors.append(f"{e.name}: catalog describes column {col}, which the table doesn't have")
            elif col not in e.table_columns():  # made by a step, then dropped by the output contract
                errors.append(f"{e.name}: catalog describes column {col}, which isn't in [contract.columns], so the "
                              f"run drops it and the table doesn't have it. Add {col} to the contract or take it out "
                              "of [catalog.columns]")
            if isinstance(meta, dict) and meta.get("classification") and meta["classification"] not in CLASSIFICATIONS:
                errors.append(f"{e.name}: column {col} classification must be one of {', '.join(CLASSIFICATIONS)}")
    return errors


def merged_catalog(project: Project, e: Any, saved: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """What a reader sees: the catalog's saved text where there is some, else the starter text in Git."""
    base = entity_catalog(e)
    key = f"{project_name(project)}:{e.name}"
    top = saved.get(key, {})
    out = {f: (top.get(f) or base[f]) for f in ("description", "tags", "classification", "terms", "steward")}
    out["certified"] = top.get("certified", "")
    # The columns the table has: the contract's, then the rest entity_output finds (what the write adds, or,
    # for an entity that keeps new columns, every column it makes). A derived, hook or lookup column a
    # strict contract leaves out is dropped before the write, so a reader never finds it (WR-690).
    from .project import entity_output  # project imports this module
    columns = list(e.columns) + sorted(set(entity_output(project, e)) - set(e.columns))
    out["columns"] = []
    for c in columns:
        b = base["columns"].get(c, {})
        s = saved.get(f"{key}#{c}", {})
        out["columns"].append({"name": c, "type": e.columns.get(c, ""),
                               "description": s.get("description") or b.get("description", ""),
                               "classification": s.get("classification") or b.get("classification", ""),
                               "terms": s.get("terms") or list(b.get("terms", []))})
    out["target"] = key
    return out


def class_level(classification: str) -> int:
    """0 for none, then 1 (public) to 4 (restricted)."""
    c = str(classification or "").lower()
    return CLASSIFICATIONS.index(c) + 1 if c in CLASSIFICATIONS else 0


def strictest_classification(cat: dict[str, Any]) -> tuple[str, str]:
    """The strictest classification in an entity's merged catalog (the table's or a column's) and where it
    is: ("restricted", "silver.customers.tax_id"). ("", "") when nothing is classified."""
    name = str(cat.get("target") or "").split(":", 1)[-1]
    best, where = str(cat.get("classification") or ""), name
    for c in cat.get("columns") or []:
        if class_level(c.get("classification") or "") > class_level(best):
            best, where = str(c["classification"]), f"{name}.{c['name']}"
    return (best, where) if best else ("", "")


def product_data_classification(project: Project, p: Product, saved: dict[str, dict[str, Any]]) -> tuple[str, str]:
    """The strictest classification of any table or column a product shares, and where it is."""
    best, where = "", ""
    for port in p.ports:
        e = project.entities.get(port.get("entity", ""))
        if e is None:
            continue
        c, w = strictest_classification(merged_catalog(project, e, saved))
        if class_level(c) > class_level(best):
            best, where = c, w
    return best, where


def publish_problems(project: Project, saved: dict[str, dict[str, Any]]) -> list[str]:
    """Promote's rule for products other teams read: every port documented and owned."""
    errors = []
    for p in project.products.values():
        if p.status != "published" or p.access == "private":
            continue
        if not p.spec.get("description"):
            errors.append(f"products/{p.name}: a {p.access} product needs a description")
        if not p.spec.get("owner"):
            errors.append(f"products/{p.name}: a {p.access} product needs an owner")
        for port in p.ports:
            e = project.entities.get(port.get("entity", ""))
            if e is None:
                continue
            cat = merged_catalog(project, e, saved)
            declared = str(p.spec.get("classification") or "")
            strictest, where = strictest_classification(cat)
            if strictest and not declared:
                errors.append(f"products/{p.name}: port {port.get('name')} shares {where}, which is "
                              f"{strictest.title()}, but the product has no classification. Classify the product "
                              f"as {strictest.title()} or stricter")
            elif declared and class_level(strictest) > class_level(declared):
                errors.append(f"products/{p.name}: port {port.get('name')} shares {where}, which is "
                              f"{strictest.title()}, but the product says {declared.title()}. Raise the product's "
                              f"classification, or change the {'table' if where == e.name else 'column'}'s")
            if not cat["description"]:
                errors.append(f"{e.name}: port {p.name}.{port.get('name')} needs a table description")
            missing = [c["name"] for c in cat["columns"] if not c["description"]]
            if missing:
                errors.append(f"{e.name}: port {p.name}.{port.get('name')} needs a description on "
                              f"{len(missing)} column{'s' if len(missing) != 1 else ''} ({', '.join(missing[:5])})")
    return errors


# Type changes every reader can still read without a change on their side.
WIDENING = {("int16", "int32"), ("int16", "int64"), ("int32", "int64"), ("float32", "float64"), ("int32", "float64")}


def _plural(n: int, one: str, many: str) -> str:
    return one if n == 1 else many


def utc_today() -> dt.date:
    """Today in UTC, the day the catalog (central/core.py) judges deprecation dates by, so this PC and
    the platform agree near midnight."""
    return dt.datetime.now(dt.timezone.utc).date()


def _stops(product: dict[str, Any]) -> dt.date | None:
    """When a catalog product deprecated with a date stops; None when it isn't, or the date can't be read."""
    if product.get("status") != "deprecated":
        return None
    try:
        return dt.date.fromisoformat(str(product.get("deprecated_on") or "").strip()[:10])
    except ValueError:
        return None


def _shut_out(link: dict[str, Any], version: str) -> bool:
    """Whether a catalog link's accepts leaves ``version`` out. Accepts the catalog holds but this app
    can't read is the consumer's to fix, so it counts as leaving it out."""
    try:
        return not accepts_version(link.get("accepts"), version)
    except ValueError:
        return True


def breaking_changes(project: Project, published: list[dict[str, Any]], env: str,
                     today: dt.date | None = None) -> tuple[list[str], list[str]]:
    """Promote's rule for products other teams read: a port may not drop or change the type of a
    column it published in ``env`` while another project reads that environment, unless the
    product's ``version`` goes up. ``published`` is the catalog's list_products.

    A reader that stored the columns it relies on (its link's [columns]) is only broken by a change
    to one of those. When the version goes up, a reader whose ``accepts`` leaves the new version out
    still blocks, unless the product was deprecated with a date that has passed: its readers were told.

    Returns (errors, notes): an error blocks the promote; a note says what a new version breaks."""
    me = project_name(project)
    today = today or utc_today()
    errors, notes = [], []
    by_id = {p["id"]: p for p in published}
    for p in project.products.values():
        if p.status == "draft":
            continue
        current = by_id.get(f"{me}/{p.name}")
        if current is None:
            continue  # never published: nobody can read it yet
        links = [c for c in current.get("consumers", [])
                 if env in (c.get("reads") or {}).values() and c["consumer_project"] != me]
        if not links:
            continue
        version = str(p.spec.get("version", 1))
        raised = version != str(current.get("version") or "1")
        stops = _stops(current)
        told = stops is not None and stops <= today
        for port in p.ports:
            e = project.entities.get(port.get("entity", ""))
            was = next((x for x in current.get("ports", []) if x["port"] == port.get("name") and x["env"] == env), None)
            if e is None or was is None:
                continue
            old, new = dict(was.get("columns") or {}), e.columns
            changed = {c: f"drops {c}" for c in old if c not in new}
            changed |= {c: f"changes {c} from {old[c]} to {new[c]}" for c in old
                        if c in new and new[c] != old[c] and (old[c], new[c]) not in WIDENING}
            if not changed:
                continue
            on_port = [c for c in links if c.get("port") in (None, "", port.get("name"))]
            # A reader that listed its columns relies on those alone; one that didn't relies on every column.
            hit = [c for c in on_port if not c.get("columns") or set(c["columns"]) & set(changed)]
            readers = sorted({c["consumer_project"] for c in hit})
            if not readers:
                if on_port:
                    spared = sorted({c["consumer_project"] for c in on_port})
                    notes.append(f"products/{p.name}: port {port.get('name')} {', '.join(changed.values())}, which "
                                 f"none of the {len(spared)} other {_plural(len(spared), 'project', 'projects')} "
                                 f"reading it in {env} rel{_plural(len(spared), 'ies', 'y')} on ({', '.join(spared)})")
                continue
            what = (f"products/{p.name}: port {port.get('name')} {', '.join(changed.values())}, and "
                    f"{len(readers)} other {_plural(len(readers), 'project', 'projects')} "
                    f"read{_plural(len(readers), 's', '')} it in {env} ({', '.join(readers)})")
            if not raised:
                errors.append(f"{what}. Keep the column{_plural(len(changed), '', 's')}, or raise version in "
                              f"products/{p.name}.toml to publish a breaking version")
                continue
            shut = [c for c in hit if _shut_out(c, version)]
            out = sorted({f"{c['consumer_project']} (link {c.get('alias') or '?'} accepts {c.get('accepts')})" for c in shut})
            if not out:
                notes.append(f"{what}; publishing it as version {version}")
            elif told and stops is not None:  # told means stops is set; this says so to the type check
                notes.append(f"{what}; publishing it as version {version}. {len(out)} "
                             f"{_plural(len(out), 'link doesn', 'links don')}'t accept it ({'; '.join(out)}), but "
                             f"the product was deprecated on {stops.isoformat()}, so "
                             f"{_plural(len(out), 'its reader', 'their readers')} had notice")
            else:
                try:
                    wider = f"{parse_accepts(shut[0].get('accepts'))[0]}-{version}"
                except ValueError:
                    wider = version
                errors.append(f"{what}. Version {version} is outside what {len(out)} "
                              f"{_plural(len(out), 'link accepts', 'links accept')}: {'; '.join(out)}. "
                              f"{_plural(len(out), 'Its project', 'Their projects')} can widen accepts in the link's file "
                              f"(for example accepts = \"{wider}\") and promote, once {_plural(len(out), 'it reads', 'they read')} "
                              f"the new version, or keep the column{_plural(len(changed), '', 's')}")
    return errors, notes


def deprecated_links(project: Project, published: list[dict[str, Any]],
                     today: dt.date | None = None) -> tuple[list[str], list[str]]:
    """Promote's rule for a project's links: a link to a product deprecated on a date that has come
    blocks the promote; one deprecated with a date still ahead is a note saying when. Runs aren't
    checked here: a running pipeline keeps reading until its team moves it."""
    today = today or utc_today()
    by_id = {p["id"]: p for p in published}
    errors, notes = [], []
    for l in project.links.values():
        product = by_id.get(l.product) or {}
        if product.get("status") != "deprecated":
            continue
        stops = _stops(product)
        if stops is None and not str(product.get("deprecated_on") or "").strip():
            notes.append(f"links/{l.alias}: {l.product} is deprecated, with no stop date set yet; "
                         "ask its owner what replaces it")
        elif stops is None:
            notes.append(f"links/{l.alias}: {l.product} is deprecated (its stop date {product['deprecated_on']} "
                         "can't be read); ask its owner what replaces it")
        elif stops <= today:
            errors.append(f"links/{l.alias}: {l.product} was deprecated on {stops.isoformat()} and its owner no longer "
                          "supports it. Move the link to what replaces it, or remove it, before promoting")
        else:
            notes.append(f"links/{l.alias}: {l.product} is deprecated and stops on {stops.isoformat()}; "
                         "move the link to what replaces it before then")
    return errors, notes


_DAY_NAMES = {"mon": "Mon", "tue": "Tue", "wed": "Wed", "thu": "Thu", "fri": "Fri", "sat": "Sat", "sun": "Sun"}
_WEEK = tuple(_DAY_NAMES)


def _days_text(days: list[str]) -> str:
    """mon..thu as "Mon to Thu" when they run on, else "Mon, Wed, Fri"."""
    idx = [_WEEK.index(d) for d in days if d in _WEEK]
    if len(idx) > 2 and idx == list(range(idx[0], idx[-1] + 1)):
        return f"{_DAY_NAMES[_WEEK[idx[0]]]} to {_DAY_NAMES[_WEEK[idx[-1]]]}"
    return ", ".join(_DAY_NAMES[_WEEK[i]] for i in idx)


def window_readers(project: Project, published: list[dict[str, Any]], env: str) -> list[str]:
    """Other projects whose links read this project's (non-draft) products in ``env``, by name."""
    mine = project_name(project)
    ids = {f"{mine}/{p.name}" for p in project.products.values() if p.status != "draft"}
    readers = set()
    for prod in published:
        if prod.get("id") not in ids:
            continue
        for link in prod.get("consumers") or []:
            reads = link.get("reads") or {}
            who = str(link.get("consumer_project") or "")
            if who and who != mine and (env in reads.values() or not reads):
                readers.add(who)
    return sorted(readers)


def change_window_notes(window: dict[str, Any] | None, project: Project, published: list[dict[str, Any]],
                        env: str, now: dt.datetime) -> list[str]:
    """A warning when a promote to ``env`` changes products other projects read, outside the platform's
    agreed change window (central/core.checked_change_window). Advice only: it never blocks. ``now`` is aware."""
    if not window or env not in (window.get("envs") or ["prod"]):
        return []
    readers = window_readers(project, published, env)
    if not readers:
        return []
    zone = str(window.get("time_zone") or "UTC")
    try:
        from zoneinfo import ZoneInfo
        local = now.astimezone(ZoneInfo(zone))
    except Exception:  # noqa: BLE001 - an unknown zone on this PC: say so rather than guess
        return [f"couldn't check the change window: this PC doesn't know the time zone {zone}"]
    day = _WEEK[local.weekday()]
    hhmm = local.strftime("%H:%M")
    if day in (window.get("days") or []) and str(window.get("start")) <= hhmm < str(window.get("end")):
        return []
    agreed = f"{_days_text(window.get('days') or [])}, {window.get('start')} to {window.get('end')} ({zone})"
    return [(f"Outside the change window: {env.title()} changes to products other projects read are agreed for {agreed}, "
            f"and it's {_DAY_NAMES[day]} {hhmm} there. {len(readers)} {_plural(len(readers), 'project reads', 'projects read')} "
            f"what's changing: {', '.join(readers)}. You can still promote.")]
