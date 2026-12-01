"""Can this action run here, and on which engine? (PAR-005, docs/capabilities.md).

``availability(capability, connection, runtime)`` answers for one capability of capability_registry.py,
one connection (a connection of a profile, connprofiles.py, or None) and the runtime the person asked
for: ``"local"`` (this PC) or a cloud platform (``"fabric"``, ``"databricks"``, ``"snowflake"``).

It adds only the connection input. Which engines exist, where they run and what they support comes
from the engines' own descriptors (engines/registry.py), through capability_registry. The answer is:

    ok          whether the action can run there now
    engine      the engine it runs on (capability_registry.entry), or None
    code        why not, for code: ok, not_on_platform, no_connection, wrong_platform, not_built,
                missing, no_local_engine
    reason      why not, as one plain sentence ("" when ok)
    next_step   what to do next, as one plain sentence
    missing     the connection fields the engine needs and the connection lacks
    planned     for not_built, the planned engines of that platform (engines/registry.py)
    simulation  a separate option, never the answer to a cloud request: the best engine on this PC,
                labelled "Simulated on this PC, not the platform's runtime"

A cloud request is never answered with a local engine. When the platform can't run it, the answer
says so and is not ok; running the simulation instead is the person's own choice.

Pure: nothing is read from disk or the network, and nothing starts.
"""

from __future__ import annotations

from typing import Any

from . import capability_registry as cr
from .engines import registry
from .engines.capabilities import LEVELS, PLATFORMS, EngineDescriptor

CLOUD = tuple(p for p in PLATFORMS if p != "local")
RUNTIMES = ("local", *CLOUD)
SIMULATED_LABEL = "Simulated on this PC, not the platform's runtime."
# What a remote engine reads from the connection before it can open a session. engines_service's
# _engine_target refuses the same gaps; Snowflake's planned engines name a warehouse in their
# requirements.
NEEDS: dict[str, tuple[str, ...]] = {
    registry.FABRIC_SPARK.id: ("workspace", "lakehouse"),
    registry.DATABRICKS_SQL.id: ("warehouse",),
    registry.DATABRICKS_CONNECT.id: ("cluster",),
    registry.SNOWFLAKE_SQL.id: ("warehouse",),
    registry.SNOWPARK_CONNECT.id: ("warehouse",),
}
FIELD_TEXT = {"workspace": "workspace", "lakehouse": "lakehouse", "warehouse": "warehouse", "cluster": "cluster"}
_ADD = {
    "workspace": "Pick the Fabric workspace in the connection",
    "lakehouse": "Attach a lakehouse to this notebook",
    "warehouse": "Add the warehouse to the connection",
    "cluster": "Add the cluster's ID to the connection",
}


def _value(conn: dict[str, Any], name: str) -> str:
    """The connection's ``name`` field, wherever its platform keeps it ("" when it has none)."""
    compute = conn.get("compute") if isinstance(conn.get("compute"), dict) else {}
    nested = conn.get(name)
    for v in (nested.get("id") if isinstance(nested, dict) else nested, conn.get(f"{name}_id"),
              compute.get(f"{name}_id") if compute else None):
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def _missing(conn: dict[str, Any], engine_id: str) -> list[str]:
    return [f for f in NEEDS.get(engine_id, ()) if not _value(conn, f)]


def _ranked(cap: cr.Capability, engines: list[EngineDescriptor]) -> list[EngineDescriptor]:
    """The engines that run ``cap``, strongest support first, registry order between equals."""
    able = [e for e in engines if cap.support(e).available]
    return sorted(able, key=lambda e: LEVELS.index(cap.support(e).level))


def _phrase(cap: cr.Capability) -> str:
    """The capability's label as a verb phrase ("run Spark SQL")."""
    return cap.label[:1].lower() + cap.label[1:]


def _names(platforms: list[str]) -> str:
    names = [cr.PLATFORM_TEXT[p] for p in platforms]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def _simulation(cap: cr.Capability) -> dict[str, Any] | None:
    local = _ranked(cap, [e for e in registry.ENGINES.values() if not e.remote])
    if not local:
        return None
    return cr.entry(cap, local[0]) | {"label": SIMULATED_LABEL, "engine_label": local[0].label}


def availability(capability: str, connection: dict[str, Any] | None, runtime: str) -> dict[str, Any]:
    """Whether ``capability`` can run on ``runtime`` with ``connection``, on which engine, and if
    not, why and what to do next. See the module docstring for the answer's shape."""
    cap = next((c for c in cr.CAPABILITIES if c.id == capability), None)
    if cap is None:
        raise ValueError(f"Unknown capability {capability!r}")
    if runtime not in RUNTIMES:
        raise ValueError(f"Unknown runtime {runtime!r}. Runtimes: {', '.join(RUNTIMES)}.")
    conn = connection or {}
    platform = str(conn.get("platform") or "") if connection is not None else None
    what = _phrase(cap)
    out: dict[str, Any] = {"capability": cap.id, "label": cap.label, "runtime": runtime, "platform": platform,
                           "ok": False, "code": "", "engine": None, "reason": "", "next_step": "", "missing": [],
                           "simulation": None, "planned": []}

    def no(code: str, reason: str, next_step: str, **more: Any) -> dict[str, Any]:
        return out | {"code": code, "reason": reason, "next_step": next_step, **more}

    def yes(engine: EngineDescriptor, next_step: str) -> dict[str, Any]:
        return out | {"ok": True, "code": "ok",
                      "engine": cr.entry(cap, engine) | {"engine_label": engine.label, "label": None},
                      "next_step": next_step}

    remote_able = _ranked(cap, [e for e in registry.ENGINES.values() if e.remote])
    clouds = [p for p in CLOUD if any(e.platform == p for e in remote_able)]

    if runtime == "local":
        local = _ranked(cap, [e for e in registry.ENGINES.values() if not e.remote])
        if not local:
            step = (f"Pick a {_names(clouds)} connection to {what} in the cloud." if clouds
                    else f"No engine in this version can {what} yet.")
            return no("no_local_engine", f"No engine on this PC can {what}.", step)
        engine = local[0]
        if "local" in cap.platforms:
            return yes(engine, f"It runs on {engine.label} and starts nothing in the cloud.")
        answer = yes(engine, f"It runs on {engine.label}, which stands in for the platform on this PC and "
                             "isn't its runtime, and it starts nothing in the cloud.")
        answer["engine"]["label"] = SIMULATED_LABEL   # this PC is never the platform's runtime
        return answer

    out["simulation"] = _simulation(cap)
    name = cr.PLATFORM_TEXT[runtime]
    if runtime not in cap.platforms:
        others = [p for p in cap.platforms if p != "local"]
        if not others:
            return no("not_on_platform", f"This action runs only on this PC, not on {name}.",
                      "Choose this PC as the runtime to run it.")
        return no("not_on_platform", f"KratosForge doesn't {what} on {name}.",
                  f"Pick a {_names(others)} connection to {what} in the cloud.")
    if connection is None:
        return no("no_connection", f"There's no {name} connection to {what} on.",
                  f"Pick a {name} connection, or add one in Settings > Connections.")
    if platform != runtime:
        theirs = cr.PLATFORM_TEXT.get(platform or "", "")
        reason = (f"This is a {theirs} connection, so it can't {what} on {name}." if theirs
                  else f"This connection doesn't say which platform it's for, so it can't {what} on {name}.")
        return no("wrong_platform", reason, f"Pick a {name} connection, or add one in Settings > Connections.")
    on_platform = [e for e in remote_able if e.platform == runtime]
    if not on_platform:
        planned = [e for e in registry.ENGINES.values() if e.remote and e.platform == runtime and not e.adapter]
        needed = [f for f in FIELD_TEXT if planned and all(f in NEEDS.get(e.id, ()) for e in planned)]
        missing = [f for f in needed if not _value(conn, f)]
        elsewhere = [p for p in clouds if p != runtime]
        if out["simulation"]:
            step = "Use the simulated run on this PC for now, knowing it isn't the platform's runtime."
        elif elsewhere:
            step = f"Pick a {_names(elsewhere)} connection to {what} in the cloud."
        else:
            step = "Nothing in this version can run it, here or in the cloud."
        if missing:
            step += f" {_ADD[missing[0]]} too, so the connection is ready when the engine arrives."
        return no("not_built", f"No engine in this version can {what} on {name}.", step, missing=missing,
                  planned=[e.id for e in planned])
    engine = on_platform[0]
    missing = _missing(conn, engine.id)
    if missing:
        gaps = " and ".join(f"no {FIELD_TEXT[f]}" for f in missing)
        return no("missing", f"The connection has {gaps}, and {engine.label} needs "
                  f"{'one' if len(missing) == 1 else 'both'} to {what}.",
                  " and ".join(a if i == 0 else a[:1].lower() + a[1:]
                               for i, a in enumerate(_ADD[f] for f in missing)) + ", then try again.",
                  missing=missing)
    bills = cr.BILLING_TEXT[engine.billing]
    return yes(engine, f"It runs on {engine.label}, which uses {bills}, so KratosForge asks before it starts.")
