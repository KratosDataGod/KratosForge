"""Command line entry point: `fabric-desktop serve | preview JOB | run JOB | history | run-schedule ID | governance check | agent ... | live-test ... | smoke-test ... | live-test-databricks ... | env-drift ... | databricks-discover ... | databricks-bundle validate ... | directlake-check ... | parity-check ... | support-bundle | audit | backup | restore | mcp | capabilities | integrations serve`."""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import traceback
import typing
import uuid
from pathlib import Path
from typing import Any

from .server import main as serve
from .service import Service


# The commands that open or change the stores in the app's data folder: refused there when a newer
# build's data format marks it (data_format.py). `serve` checks in server.main, the agent in its home.
DATA_COMMANDS = {"mcp", "integrations", "run-schedule", "run-notebooks", "run-notebook", "clean-local", "restore"}


# Commands that don't say whose sign-in they use: the app's own processes (serve, mcp, integrations,
# the agent) and the runs no one watches, whose output goes to a log file.
QUIET_SIGN_IN = {"serve", "mcp", "integrations", "agent", "run-schedule", "run-notebooks", "run-notebook"}
_identity_said = False


def _unattended(args: argparse.Namespace) -> bool:
    """--yes with no terminal to answer in (a CI runner, a remote session): nobody is there to finish a sign-in
    window, and Windows sign-in waits for its window with no limit. Such a run opens none: a token it can't get
    without one fails its step at once and says to sign in first."""
    stdin = sys.stdin
    return bool(getattr(args, "yes", False)) and not (stdin is not None and not stdin.closed and stdin.isatty())


def _sign_in_options(args: argparse.Namespace, tenant: str | None) -> dict[str, Any]:
    """The Authenticator's options for a tenant command: the organization picked in Settings, and no windows
    for an unattended run."""
    options: dict[str, Any] = {"tenant": tenant} if tenant else {}
    if _unattended(args):
        options["interactive"] = False
    return options


def _say_identity(credential: Any) -> None:
    """Before a command's first Fabric call, one line on stderr naming the account and tenant it uses.
    Windows sign-in can sign in with no window at all, even with an empty data folder."""
    global _identity_said
    if _identity_said:
        return
    _identity_said = True
    user = credential.signed_in_user() or "an account with no user name"
    tenant = credential.signed_in_tenant()
    where = (f"a guest in tenant {tenant}" if credential.is_guest() else f"tenant {tenant}") if tenant else "tenant not known"
    how = "your Windows sign-in" if getattr(credential, "broker", False) else "your sign-in"
    print(f"Using {how}: {user} ({where})", file=sys.stderr, flush=True)


def main(argv: list[str] | None = None) -> None:
    from . import net_trust
    net_trust.use_system_store()  # before any HTTPS: a network that inspects HTTPS signs with a root Windows trusts
    parser = argparse.ArgumentParser(prog="fabric-desktop")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="run the JSON-lines server for the desktop app")
    sub.add_parser("sign-in", help="sign in to Fabric and OneLake")
    for name in ("preview", "run"):
        p = sub.add_parser(name, help=f"{name} a job file")
        p.add_argument("job")
    sub.add_parser("history", help="show recent runs")
    p = sub.add_parser("run-schedule", help="run one of this PC's schedules (Windows Task Scheduler calls this)")
    p.add_argument("schedule_id")
    p.add_argument("--manual", action="store_true", help="started with Run now, not by the schedule")
    p = sub.add_parser("run-notebooks", help="run a batch of notebooks started from Home (the app starts this)")
    p.add_argument("batch_id")
    p = sub.add_parser("run-notebook", help="run one notebook of a batch started from Home (run-notebooks starts this)")
    p.add_argument("batch_id")
    p.add_argument("index", type=int)
    agent = sub.add_parser("agent", help="the headless agent: run, check, enqueue, status, requeue, prune")
    agent.add_argument("--config", help="agent.toml (default: FABRIC_DESKTOP_AGENT_CONFIG, then "
                                        "%%ProgramData%%\\FabricDesktop\\agent.toml or /etc/fabric-desktop/agent.toml)")
    agent_sub = agent.add_subparsers(dest="agent_command", required=True)
    agent_sub.add_parser("run", help="run until stopped (the service command)")
    agent_sub.add_parser("check", help="check agent.toml, the project and the sign-in, then exit")
    agent_sub.add_parser("status", help="queue counts, schedules and the latest jobs")
    p = agent_sub.add_parser("enqueue", help="queue a run of an environment")
    p.add_argument("env")
    p.add_argument("entities", nargs="*", help="entities to run (default: all)")
    p.add_argument("--backfill", default="", choices=["", "full"], help="full: rebuild from the whole source")
    p.add_argument("--cascade", action="store_true", help="with one entity: rebuild it and everything downstream")
    p = agent_sub.add_parser("requeue", help="put a dead or failed job back in the queue, attempts reset")
    p.add_argument("job_id")
    p = agent_sub.add_parser("prune", help="remove finished jobs older than agent.queue_retention_days "
                                           "(the agent does this at start and daily)")
    p.add_argument("--days", type=float, help="older than this many days (default: agent.queue_retention_days)")
    p.add_argument("--dry-run", action="store_true", help="only list what would be removed")
    p = sub.add_parser("clean-local", help="delete local copies of lakehouse data unused for a while "
                                           "(the app does this at start)")
    p.add_argument("--days", type=int, help="older than this many days (default: the local_retention_days setting)")
    p.add_argument("--dry-run", action="store_true", help="only list what would be deleted")
    p = sub.add_parser("backup", help="save this PC's settings, notebooks, schedules and history to a zip "
                                      "(never sign-in tokens)")
    p.add_argument("--out", default=".", help="folder to save it in (default: here)")
    p.add_argument("--agent-home", help="also back up this agent's queue and alerts (its FABRIC_DESKTOP_HOME)")
    p = sub.add_parser("restore", help="check a backup and show what it would restore; --yes restores it")
    p.add_argument("backup")
    p.add_argument("--agent-home", help="also restore the agent's queue and alerts into this folder")
    p.add_argument("--yes", action="store_true", help="restore it (close the app first)")
    live = sub.add_parser("live-test", help="check sign-in, the Fabric API, OneLake and Delta against a test workspace")
    live.add_argument("--workspace", help="the test workspace's id; its description must contain fabric-desktop-live-test")
    live.add_argument("--dry-run", action="store_true", help="say what it would do and write nothing")
    live.add_argument("--yes", action="store_true", help="run without asking first")
    live.add_argument("--out", default="live-test-results", help="folder for results (default: live-test-results)")
    live.add_argument("--agent-config", help="sign in as this agent.toml's identity instead of as you")
    live.add_argument("--cleanup", metavar="LEDGER", help="delete what an earlier run's ledger.json lists, then exit")
    live.add_argument("--all", action="store_true", help="also run the opt-in checks (concurrent Delta writers, "
                      "notebook publish, pipeline definition, pipeline mailbox, OneLake lease, MERGE profile); they "
                      "create items and use capacity")
    live.add_argument("--check", action="append", default=[], metavar="ID",
                      choices=["delta.concurrent", "notebook.publish", "pipeline.definition", "pipeline.mailbox",
                               "lease.onelake", "delta.merge_profile", "model.bpa"],
                      help="also run this opt-in check (repeat for more)")
    live.add_argument("--run-in-fabric", action="store_true",
                      help="also run the published test notebook in Fabric; spends Spark capacity")
    live.add_argument("--bpa-model", default="", metavar="NAME",
                      help="model.bpa: the semantic model to check (needed when the workspace has more than one)")
    dbx = sub.add_parser("live-test-databricks", help="check sign-in, Unity Catalog, a SQL warehouse and Databricks "
                         "Connect against a test warehouse and cluster")
    dbx.add_argument("--profile", help="the Databricks CLI profile to sign in with (in ~/.databrickscfg)")
    dbx.add_argument("--host", help="the workspace address, signing in with databricks auth login instead of a profile")
    dbx.add_argument("--warehouse", help="the test SQL warehouse's id; it needs the fabric-desktop-live-test tag")
    dbx.add_argument("--cluster", default="", help="also test Databricks Connect on this cluster; it needs the tag too")
    dbx.add_argument("--stop-compute", action="store_true",
                     help="afterwards, stop the warehouse and terminate the cluster if they were stopped before the run")
    dbx.add_argument("--dry-run", action="store_true", help="say what it would do; signs in to nothing")
    dbx.add_argument("--yes", action="store_true", help="run without asking first (it may start billable compute)")
    dbx.add_argument("--out", default="live-test-results", help="folder for results (default: live-test-results)")
    smoke = sub.add_parser("smoke-test", help="the ten-flow tenant smoke test (PB-002): its automated parts, "
                           "and a checklist for the rest")
    smoke.add_argument("--workspace", required=True,
                       help="the test workspace's id; its description must contain fabric-desktop-live-test")
    smoke.add_argument("--dry-run", action="store_true", help="say what it would do and write nothing")
    smoke.add_argument("--yes", action="store_true", help="run without asking first")
    smoke.add_argument("--out", default="smoke-test-results", help="folder for results (default: smoke-test-results)")
    smoke.add_argument("--run-in-fabric", action="store_true",
                       help="also run the published test notebook in Fabric (flow 6); spends Spark capacity")
    smoke.add_argument("--platform", action="store_true",
                       help="also run the central platform flows 11-16 (PB-052): make a platform in the test workspace, "
                            "use it and delete it again")
    smoke.add_argument("--platform-upgrade", action="store_true",
                       help="with --platform: start from the platform a previous build made in the test workspace; "
                            "its items are taken over and deleted at the end, unless --platform-keep")
    smoke.add_argument("--warehouse",
                       help="also run flow 17 (WR-218): the local T-SQL cases against this Warehouse item in the test "
                            "workspace, in a scratch schema it drops at the end; uses the warehouse's capacity")
    smoke.add_argument("--platform-keep", action="store_true",
                       help="with --platform: leave the platform in place to look at; delete it by hand afterwards")
    drift = sub.add_parser("env-drift", help="compare a Fabric Environment item's published libraries and runtime "
                                            "with this PC's packages (read only)")
    drift.add_argument("--workspace", required=True, help="the workspace id")
    drift.add_argument("--environment", required=True, help="the Environment item's id")
    drift.add_argument("--notebook", help="also count this notebook's environment on this PC")
    drift.add_argument("--json", action="store_true", help="print the result as JSON")
    disc = sub.add_parser("databricks-discover", help="list an Azure Databricks workspace's SQL warehouses, clusters "
                                                   "and Unity Catalog catalogs (read only: nothing starts)")
    disc.add_argument("--profile", help="the Databricks CLI profile to sign in with")
    disc.add_argument("--host", help="or the workspace URL, signing in with the Databricks CLI (databricks auth login)")
    disc.add_argument("--no-catalogs", action="store_true", help="leave out the Unity Catalog catalogs")
    disc.add_argument("--json", action="store_true", help="print the result as JSON")
    dab = sub.add_parser("databricks-bundle", help="Databricks Asset Bundles on this PC (no CLI, network or workspace)")
    dab_sub = dab.add_subparsers(dest="databricks_bundle_command", required=True)
    p = dab_sub.add_parser("validate", help="check databricks.yml and its includes, one line per finding as "
                                            "file:line:column: severity: path: message; exit 1 if there are errors")
    p.add_argument("folder", help="the folder that holds databricks.yml")
    p.add_argument("--json", action="store_true", help="print the findings as JSON")
    g = dab_sub.add_parser("pipelines", help="list each pipeline's datasets, flows and reads, from its source "
                                             "files on this PC (read, never run)")
    g.add_argument("folder", help="the folder that holds databricks.yml")
    g.add_argument("--json", action="store_true", help="print them as JSON")
    p = sub.add_parser("directlake-check", help="predict whether a semantic model will fall back to DirectQuery, from "
                                                "its definition and local Delta tables (no network, OneLake or Fabric); "
                                                "exit 0 within limits, 1 will or might fall back, 2 not checked or bad "
                                                "input")
    p.add_argument("--model", required=True, help="a TMDL folder (with definition/) or a model.bim file on this PC")
    p.add_argument("--table", action="append", default=[], metavar="NAME=PATH",
                   help="a local Delta table folder for a model table, by the table's name or the entity its Direct "
                        "Lake partition reads; repeat for each table. A table with none is Not checked")
    p.add_argument("--sku", default="F64", help="the capacity whose limits to check against (default F64; P1 to P5 "
                                                "and FT1 are read as their F SKU)")
    p.add_argument("--horizon-days", type=int, default=90, help="how far ahead the forecast looks (default 90)")
    p.add_argument("--json", action="store_true", help="print the result as JSON")
    bundle = sub.add_parser("support-bundle", help="save a zip of versions, settings sources and recent logs, "
                                                   "with secrets and personal details taken out")
    bundle.add_argument("--out", default=".", help="folder to save it in (default: here)")
    bundle.add_argument("--agent-home", help="also include this agent's log (its FABRIC_DESKTOP_HOME). "
                                                 "Without it, this PC's agent log is included when there is one")
    bundle.add_argument("--preview", action="store_true", help="say what the bundle would hold, without saving it")
    trail = sub.add_parser("audit", help="show this PC's audit trail, or check that no line was changed or removed")
    trail.add_argument("--verify", action="store_true", help="check the hash chain and exit 1 if it is broken")
    trail.add_argument("--limit", type=int, default=50, help="how many of the newest lines to show (default 50)")
    trail.add_argument("--action", default="", help="only this action, such as meta_promote")
    trail.add_argument("--folder", help="the audit folder (default: this PC's, or an agent home's audit folder)")
    trail.add_argument("--agent-home", help="an agent's FABRIC_DESKTOP_HOME: use its trail (<home>\\audit) instead")
    trail.add_argument("--export", metavar="FILE", help="copy the trail to FILE with a manifest IT can check on its own")
    trail.add_argument("--since", default="", help="with --export: from this date (YYYY-MM-DD) or time on")
    trail.add_argument("--replace", action="store_true", help="with --export: replace an earlier export of that name")
    trail.add_argument("--verify-export", metavar="FILE", help="check an export and its manifest; with --folder, "
                                                                "also that its lines are that trail's own; exit 1 if not")
    p = sub.add_parser("mcp", help="serve the Model Context Protocol on stdin/stdout, for an external AI tool to start")
    p.add_argument("--client", default="", help="the client id Settings > Integrations gave this tool")
    sub.add_parser("capabilities", help="print every capability external tools can use, with schemas, as JSON")
    p = sub.add_parser("parity-check", help="run the cross-platform verification cases on this PC (local evidence only; "
                                            "no network), or with --on on a platform's warehouse")
    p.add_argument("--case", help="one case id (default: every case)")
    p.add_argument("--dialect", help="one dialect: spark, databricks, snowflake, tsql or duckdb")
    p.add_argument("--on", choices=("snowflake", "databricks"),
                   help="run the cases on this platform's warehouse instead, read-only (it may resume or start a "
                        "warehouse that bills). Needs --connection and an approval")
    p.add_argument("--connection", default="", metavar="NAME",
                   help="with --on: the connection, as Settings > Connections names it (profile:<id>:<connection>, "
                        "or cli:<name> for a Databricks CLI profile)")
    p.add_argument("--approve", action="store_true",
                   help="with --on: approve this run on the connection's warehouse for 60 minutes. It may resume "
                        "or start a warehouse that bills")
    p.add_argument("--out", help="a folder to write the run records to as JSON (default: write nothing)")
    p.add_argument("--json", action="store_true", help="print the records as JSON")
    integ = sub.add_parser("integrations", help="external AI tools: the local HTTP API")
    integ_sub = integ.add_subparsers(dest="integrations_command", required=True)
    p = integ_sub.add_parser("serve", help="run the local HTTP API on 127.0.0.1 (the app starts this when it's switched on)")
    p.add_argument("--port", type=int, default=47615)
    p.add_argument("--parent-pid", type=int, default=0, help="stop when this process ends")
    pipe = sub.add_parser("pipeline", help="read and check a Fabric pipeline definition on this PC (nothing runs)")
    pipe_sub = pipe.add_subparsers(dest="pipeline_command", required=True)
    for name, text in (("validate", "list problems with their JSON paths; exit 1 if there are errors"),
                       ("inspect", "print the activities, dependencies, expressions and diagnostics as JSON"),
                       ("export", "print the definition in another format"),
                       ("compat", ("what this version can do with each activity (classification, capacity, "
                                  "properties); exit 1 if there are errors"))):
        p = pipe_sub.add_parser(name, help=text)
        p.add_argument("path", help="pipeline-content.json, a getDefinition result, or a <name>.DataPipeline folder")
        if name == "export":
            p.add_argument("--format", choices=["pipeline_content", "item_definition", "git_folder"])
        if name == "compat":
            p.add_argument("--json", action="store_true", help="print the whole report as JSON")
    p = pipe_sub.add_parser("activities", help="print the activity registry, or one type's entry, as JSON")
    p.add_argument("type", nargs="?", help="an activity type, such as Copy or TridentNotebook")
    p = pipe_sub.add_parser("run", help="run the pipeline on this PC (control flow, child pipelines, notebooks and "
                                        "mocks; no Fabric job is started); exit 0 if it succeeds")
    p.add_argument("path", help="pipeline-content.json, a getDefinition result, or a <name>.DataPipeline folder")
    p.add_argument("--param", action="append", default=[], metavar="NAME=VALUE", help="a pipeline parameter")
    p.add_argument("--mocks", help="JSON file: {activity name: {status, output, error, seconds}}")
    p.add_argument("--child", action="append", default=[], metavar="KEY=PATH",
                   help="a child pipeline's definition, by referenceName or pipelineId")
    p.add_argument("--max-parallel", type=int, default=4)
    p.add_argument("--wait-scale", type=float, default=1.0, help="multiply every wait by this (0 for none)")
    p.add_argument("--timeout", type=float, help="stop the run after this many seconds")
    p.add_argument("--notebook", action="append", default=[], metavar="KEY=NOTEBOOK",
                   help="run a Notebook activity (by activity name or notebookId) with a notebook saved in "
                        "KratosForge; its writes go to the run's own folder in the lakehouse")
    p.add_argument("--allow-uncontained", action="store_true",
                   help="let notebooks call the network or read files on this PC")
    p.add_argument("--keep-outputs", action="store_true", help="keep the run's folder in the lakehouse")
    p.add_argument("--read-lakehouse", action="store_true",
                   help="let Lookup and Get Metadata read the lakehouse their dataset names (reads only)")
    p.add_argument("--workspace", metavar="ID", help="the pipeline's own workspace, for datasets that leave it out")
    p.add_argument("--sql-project", action="append", default=[], metavar="KEY=PROJECT",
                   help="run a Script activity (by activity or connection name) in a local data project")
    p.add_argument("--json", action="store_true", help="print the whole run record as JSON")
    p = pipe_sub.add_parser("schedule", help="run a <name>.DataPipeline folder on this PC on a schedule (Windows "
                                             "Task Scheduler); every step must run here or have a mock")
    p.add_argument("path", help="a <name>.DataPipeline folder; it is read again at every run")
    when = p.add_mutually_exclusive_group(required=True)
    when.add_argument("--at", action="append", metavar="HH:MM", help="a time of day (daily, or on --weekday days)")
    when.add_argument("--every-minutes", type=int, metavar="N", help="every N minutes")
    p.add_argument("--weekday", action="append", default=[], metavar="DAY", help="Monday ... Sunday (with --at)")
    p.add_argument("--param", action="append", default=[], metavar="NAME=VALUE",
                   help="a pipeline parameter (SecureString values are never kept; the default applies)")
    p.add_argument("--mocks", help="JSON file: {activity name: {status, output, error, seconds}}")
    p.add_argument("--notebook", action="append", default=[], metavar="KEY=NOTEBOOK",
                   help="run a Notebook activity with a notebook saved in KratosForge")
    p.add_argument("--read-lakehouse", action="store_true",
                   help="let Lookup, Get Metadata and Script read the lakehouse their dataset names (reads only)")
    p.add_argument("--workspace", metavar="ID", help="the pipeline's own workspace, for datasets that leave it out")
    p.add_argument("--sql-project", action="append", default=[], metavar="KEY=PROJECT",
                   help="run a Script activity (by activity or connection name) in a local data project")
    gov = sub.add_parser("governance", help="governance policies: check a project offline, or take its policy package")
    gov_sub = gov.add_subparsers(dest="governance_command", required=True)
    p = gov_sub.add_parser("check", help="check the project against its policies from a policy package, with no platform, "
                                         "Fabric or OneLake call; exit 1 if an Error finding isn't excepted")
    p.add_argument("--package", help="a policy package file (default: the latest one on this PC for the project)")
    p.add_argument("--expect-sha256", metavar="HASH",
                   help="refuse the package unless its SHA-256 is this (default: KRATOSFORGE_POLICY_PACKAGE_SHA256); "
                        "keep it where a pull request can't change it, such as a protected CI variable")
    p.add_argument("--require-pin", action="store_true",
                   help="exit 2 when no SHA-256 is given, so a missing CI variable can't run the check unpinned")
    p.add_argument("--max-age", type=float, metavar="DAYS", help="refuse a package taken more than this many days ago")
    p.add_argument("--project", help="the metadata project's folder (default: the project open in the app)")
    p.add_argument("--json", action="store_true", help="print the whole result as JSON")
    p = gov_sub.add_parser("package", help="take the project's policy package from the platform (it reads the platform) "
                                           "and keep it on this PC; --out also writes it there")
    p.add_argument("--out", help="also write the package to this file, such as one a CI job reads with --package")
    p.add_argument("--project", help="the metadata project's folder (default: the project open in the app)")
    ci = sub.add_parser("ci", help="a team's CI pipeline: run a project's checks and a deploy plan from files "
                                   "(nothing signs in or calls Fabric)")
    ci_sub = ci.add_subparsers(dest="ci_command", required=True)
    p = ci_sub.add_parser("check", help="run the save gate, the project's tests, governance and a deploy plan; "
                                        "exit 0 passed, 1 a check failed, 2 couldn't check")
    p.add_argument("--project", help="a metadata project's folder: runs its save gate and its tests/test_*.py")
    p.add_argument("--package", help="a policy package file: also runs governance check against it")
    p.add_argument("--expect-sha256", metavar="HASH",
                   help="refuse the package unless its SHA-256 is this (default: KRATOSFORGE_POLICY_PACKAGE_SHA256)")
    p.add_argument("--require-pin", action="store_true",
                   help="run governance and refuse it when no SHA-256 is given, so a missing CI variable can't pass")
    p.add_argument("--max-age", type=float, metavar="DAYS", help="refuse a package taken more than this many days ago")
    p.add_argument("--deploy-env", metavar="ENV",
                   help="also plan a deploy: apply parameter.yml for this environment (as TEST) to the Fabric Git folder")
    p.add_argument("--repo", default=".", help="with --deploy-env: the repository's folder (default: this folder)")
    p.add_argument("--deploy-folder", default="", metavar="PATH",
                   help="with --deploy-env: the items' folder inside the repository (default: its root)")
    p.add_argument("--workspace-id", default="", metavar="GUID",
                   help="with --deploy-env: the target workspace's id, for $workspace.$id and the other-workspace check "
                        "(a pipeline variable; Fabric is read only with --compare-workspace)")
    p.add_argument("--workspace-name", default="", metavar="NAME", help="with --deploy-env: for $workspace.$name")
    p.add_argument("--compare-workspace", choices=("items", "definitions"), default="",
                   help="with --deploy-env and --workspace-id: also compare the plan with the workspace, signed in as "
                        "the pipeline's own identity through the Azure CLI it signed in (azure/login or AzureCLI@2). "
                        "items: list its items (Viewer role); definitions: also read each matching item's definition "
                        "(Contributor role). Only reads are sent; no token is written")
    p.add_argument("--part", choices=("all", "policy", "code"), default="all",
                   help="policy: governance and the deploy plan, importing none of the project's Python; code: the "
                        "save gate and tests, which import it, in a child process. Run each in its own required job "
                        "(default: both, in that order)")
    p.add_argument("--report", metavar="FILE", help="also write the JSON report to this file")
    p.add_argument("--json", action="store_true", help="print the JSON report instead of lines")
    nb = sub.add_parser("nb", help="notebooks: check an .ipynb file (validate and open run nothing), or run one with "
                                   "no screen or sign-in, for CI (run)")
    nb_sub = nb.add_subparsers(dest="nb_command", required=True)
    p = nb_sub.add_parser("validate", help="list what Validate finds, one line per finding as file:line:column: "
                                           "severity: message; exit 1 if there are errors")
    p.add_argument("path", nargs="?", help="an .ipynb file")
    p.add_argument("--path-from-env", metavar="NAME",
                   help="read the file's path from this environment variable (VS Code's task does, so no shell reads it)")
    p.add_argument("--runs-on", choices=["pc", "fabric"],
                   help="where it will run (default: the notebook's own Runs on, if it's set)")
    p.add_argument("--json", action="store_true", help="print the whole result as JSON")
    p = nb_sub.add_parser("open", help="show an .ipynb file in KratosForge (a kratosforge:// link; nothing runs)")
    p.add_argument("path", nargs="?", help="an .ipynb file in the notebooks folder or a notebooks repository")
    p.add_argument("--path-from-env", metavar="NAME", help="read the file's path from this environment variable")
    p.add_argument("--print", action="store_true", help="print the link instead of opening it")
    p = nb_sub.add_parser("run", help="run an .ipynb file from start to end in a separate process, with no screen and no "
                                      "sign-in (for CI); exit 0 every cell ran, 1 a cell failed, 2 it couldn't run")
    p.add_argument("path", help="an .ipynb file; it runs from the folder you run this in")
    p.add_argument("--param", action="append", default=[], metavar="NAME=VALUE",
                   help="set a variable after the cell tagged parameters (before the first cell if none is); a value "
                        "that reads as JSON is that value, anything else is text. Repeat for more")
    p.add_argument("--keep-outputs", metavar="FILE", help="also write the notebook with each cell's outputs to this .ipynb")
    p.add_argument("--timeout", type=float, default=3600.0, metavar="SECONDS",
                   help="stop the run, and everything it started, after this many seconds (default 3600)")
    p.add_argument("--report", metavar="FILE", help="also write the JSON report to this file")
    p.add_argument("--json", action="store_true", help="print the JSON report instead of lines")
    tpl = sub.add_parser("templates", help="enterprise notebook templates: Silver, Gold dimensions and facts "
                                           "(nothing runs and nothing reaches a platform)")
    tpl_sub = tpl.add_subparsers(dest="templates_command", required=True)
    tpl_sub.add_parser("list", help="list the templates for each platform")
    p = tpl_sub.add_parser("new", help="copy a template to a new notebook file to fill in")
    p.add_argument("platform", choices=["fabric", "databricks", "snowflake"])
    p.add_argument("kind", choices=["silver", "gold_dim_type1", "gold_dim_type2", "gold_fact"])
    p.add_argument("out", help="the new .ipynb file (it must not exist yet)")
    p = tpl_sub.add_parser("check", help="say whether a notebook still conforms to its template, so the enterprise "
                                         "can support it, and list each change; exit 1 if it doesn't conform")
    p.add_argument("path", help="an .ipynb file made from a template")
    p.add_argument("--json", action="store_true", help="print the whole result as JSON")
    p = tpl_sub.add_parser("handover", help="ask the enterprise to take over a conforming notebook: marks the "
                                            "notebook and writes the handover record next to it")
    p.add_argument("path", help="an .ipynb file made from a template")
    p.add_argument("--domain", required=True, help="the domain handing it over")
    p.add_argument("--owner", required=True, help="who in the domain owns its parameters")
    p = tpl_sub.add_parser("accept", help="the enterprise accepts a requested handover; refused unless the notebook's "
                                          "code and parameter values match the handover record")
    p.add_argument("path", help="an .ipynb file whose handover was requested")
    p.add_argument("--by", required=True, help="who in the enterprise accepts it")
    p.add_argument("--record", help="the handover record the enterprise reviewed (default: <notebook>.handover.json)")
    fb = sub.add_parser("blocks", help="Forge Blocks: reusable engineering components that write notebook code "
                                       "(nothing reaches a platform)")
    fb_sub = fb.add_subparsers(dest="blocks_command", required=True)
    p = fb_sub.add_parser("list", help="list the standard blocks, with each engine's compatibility")
    p.add_argument("--search", default="", help="only blocks whose name, description or tags hold these words")
    p.add_argument("--category", default="", help="only this category (quality, keys, incremental, ...)")
    p.add_argument("--json", action="store_true", help="print the whole result as JSON")
    p = fb_sub.add_parser("matrix", help="where each block's code runs: This PC, Microsoft Fabric, Databricks and "
                                         "Snowflake (verified only where a recorded test run passed)")
    p.add_argument("--json", action="store_true", help="print each platform's runtimes and notes as JSON")
    p.add_argument("block", nargs="?", help="one block id (default: all)")
    p = fb_sub.add_parser("show", help="a block's parameters, inputs, outputs, limits and compatibility")
    p.add_argument("block", help="the block id, for example quality.required_fields")
    p = fb_sub.add_parser("generate", help="write a block's code for one engine from a configuration")
    p.add_argument("block", help="the block id")
    p.add_argument("--engine", required=True, choices=["polars", "duckdb", "pyspark"])
    p.add_argument("--config", default="{}", help="the configuration as JSON, or @file.json")
    p.add_argument("--json", action="store_true", help="print the cells and compatibility as JSON instead of the code")
    p = fb_sub.add_parser("verify", help="run blocks' own tests on this PC's engines (Polars, DuckDB, and Apache "
                                         "Spark when installed)")
    p.add_argument("block", nargs="?", help="one block id (default: all)")
    p.add_argument("--engine", action="append", choices=["polars", "duckdb", "pyspark"],
                   help="an engine to run (repeatable; default: polars and duckdb, plus pyspark when installed)")
    p.add_argument("--record", metavar="FILE", help="merge green runs into this verification.json (for maintainers)")
    p = fb_sub.add_parser("save", help="save a configured block as an asset in a library folder")
    p.add_argument("block", help="the block id")
    p.add_argument("--engine", required=True, choices=["polars", "duckdb", "pyspark"])
    p.add_argument("--config", default="{}", help="the configuration as JSON, or @file.json")
    p.add_argument("--name", required=True, help="the asset's name")
    p.add_argument("--folder", required=True, help="the library folder (a repository's forge-library folder, say)")
    p = fb_sub.add_parser("compose", help="turn a recipe (several configured blocks, in order) into one notebook; "
                                          "every step is checked first and nothing runs")
    p.add_argument("recipe", help="the recipe JSON file (kratosforge/forge-recipe@1)")
    p.add_argument("--engine", choices=["polars", "duckdb", "pyspark"], help="write it for this engine instead of the recipe's")
    p.add_argument("--out", help="write a new .ipynb file (it must not exist yet); default: print the code")
    p = fb_sub.add_parser("library", help="list the assets in a library folder")
    p.add_argument("folder", help="the library folder")
    p.add_argument("--search", default="", help="only assets whose name, description or tags hold these words")
    args = parser.parse_args(argv)
    if args.command not in QUIET_SIGN_IN:
        from . import auth
        auth.announce = _say_identity

    if args.command in DATA_COMMANDS:
        from . import data_format
        from .service import data_dir
        try:
            data_format.check(data_dir())
        except data_format.NewerData as exc:
            print(exc, file=sys.stderr)
            raise SystemExit(2) from None
    if args.command == "mcp":
        from .integrations.mcp_server import run_stdio
        run_stdio(args.client)
        return
    if args.command == "capabilities":
        from .integrations.registry import default_registry
        print(json.dumps({"capabilities": [c.describe() for c in default_registry().all()]}, indent=2))
        return
    if args.command == "parity-check":
        raise SystemExit(_parity_check(args))
    if args.command == "integrations":
        from .integrations.http_server import serve as serve_http
        raise SystemExit(serve_http(args.port, args.parent_pid))
    if args.command == "pipeline":
        raise SystemExit(_pipeline(args))
    if args.command == "governance":
        raise SystemExit(_governance(args))
    if args.command == "ci":
        raise SystemExit(_ci_check(args))
    if args.command == "templates":
        raise SystemExit(_templates(args))
    if args.command == "blocks":
        raise SystemExit(_blocks(args))
    if args.command == "nb":
        if args.nb_command == "run":
            raise SystemExit(_nb_run(args))
        raise SystemExit(_nb_open(args) if args.nb_command == "open" else _nb_validate(args))
    if args.command == "serve":
        serve()
        return
    if args.command == "agent":
        raise SystemExit(_agent(args))
    if args.command == "clean-local":
        from . import app_settings, retention
        from .service import data_dir
        days = args.days if args.days is not None else app_settings.value("local_retention_days")
        result = retention.sweep(data_dir(), days, dry_run=args.dry_run)
        verb = "Would delete" if args.dry_run else "Deleted"
        print(f"{verb} {len(result['removed'])} local copies ({result['bytes'] / 1e6:.1f} MB) unused for {days} days")
        for path in result["removed"]:
            print(f"  {path}")
        return
    if args.command == "env-drift":
        raise SystemExit(_env_drift(args))
    if args.command == "databricks-discover":
        raise SystemExit(_databricks_discover(args))
    if args.command == "databricks-bundle":
        raise SystemExit(_databricks_bundle_validate(args))
    if args.command == "directlake-check":
        raise SystemExit(_directlake_check(args))
    if args.command == "live-test":
        raise SystemExit(_live_test(args))
    if args.command == "live-test-databricks":
        raise SystemExit(_live_test_databricks(args))
    if args.command == "smoke-test":
        raise SystemExit(_smoke_test(args))
    if args.command == "support-bundle":
        from pathlib import Path

        from .support_bundle import create, default_agent_home, preview
        # The agent found as Settings finds it (PB-062: the two bundles hold the same files).
        agent_home = Path(args.agent_home) if args.agent_home else default_agent_home()
        if args.preview:
            shown = preview(agent_home=agent_home)
            print("\n".join(f"{f['name']}  {f['bytes']:,} bytes" for f in shown["files"]))
            print()
            print(shown["contents"], end="")
            return
        print(create(Path(args.out), agent_home=agent_home))
        return
    if args.command == "audit":
        raise SystemExit(_audit(args))
    if args.command in ("backup", "restore"):
        raise SystemExit(_backup(args))
    if args.command == "run-schedule":
        _run_schedule(args.schedule_id, "manual" if args.manual else "schedule")
        return
    if args.command in ("run-notebooks", "run-notebook"):
        _run_notebooks(args)
        return
    import requests

    from .fabric_api import FabricError
    from .redact import one_line, secrets

    service = Service()
    try:
        outcome = {
            "sign-in": lambda: service.sign_in(),
            "preview": lambda: service.preview_job(args.job, limit=10),
            "run": lambda: service.run_job(args.job),
            "history": lambda: service.history(),
        }[args.command]()
    except (FabricError, requests.RequestException, PermissionError, ValueError, OSError) as exc:
        # What Fabric, the job file or this PC refused: one line to read, not a traceback.
        what = {"sign-in": "sign in", "preview": f"preview {getattr(args, 'job', '')}",
                "run": f"run {getattr(args, 'job', '')}", "history": "show the run history"}[args.command]
        print(f"Couldn't {what}: {one_line(exc, 1000)}", file=sys.stderr)
        # The traceback, for when that line isn't enough: at debug level for a caller that logs, and on stderr
        # with FABRIC_DESKTOP_DEBUG=1. Credential-shaped values are removed from it either way.
        trace = secrets("".join(traceback.format_exception(exc)))
        # As one_line does: a control character between a keyword and its value hides the pair from the first
        # pass, so fold them (keeping line breaks and tabs) and remove again.
        trace = secrets("".join(c if c.isprintable() or c in "\n\t" else " " for c in trace))
        logging.getLogger(__name__).debug("%s failed: %s", args.command, trace)
        if os.environ.get("FABRIC_DESKTOP_DEBUG") == "1":
            print(trace, end="", file=sys.stderr)
        raise SystemExit(1) from None
    print(json.dumps(outcome, indent=2, default=str))


def _agent(args: argparse.Namespace) -> int:
    from . import agent_config, logs
    from .agent import Agent

    run = args.agent_command == "run"

    def stopped(home: Path | None, stage: str, exc: BaseException, code: int = 2) -> int:
        """``agent run`` didn't start: say why, and keep it on this machine (agent_start.py)."""
        print(exc)
        if run:
            from . import agent_start
            agent_start.record(home, stage, exc, code)
        return code

    try:
        config = agent_config.load(args.config)
    except (FileNotFoundError, agent_config.ConfigError) as exc:
        return stopped(None, "settings", exc)
    if args.agent_command in ("run", "enqueue", "requeue", "prune"):
        from . import data_format
        try:
            data_format.check(config.home)
        except data_format.NewerData as exc:
            return stopped(config.home, "data", exc)
    if run:
        from .mailbox import ControlFolderInUse
        try:
            log = logs.setup(config.name, config.home / "logs", config.log_level)
            logs.report_native_crashes(config.home / "logs")
            Agent(config, log=log).run_forever()
        except ControlFolderInUse as exc:
            return stopped(config.home, "start", exc)
        except Exception as exc:  # anything else that stops it, before or after its own log starts
            log = logging.getLogger("fabric_desktop.agent")
            if log.handlers:  # its own redacting handlers; with none, Python would print the raw error
                log.exception("agent stopped by an error")
            print(f"The agent stopped: {type(exc).__name__}")
            from . import agent_start
            agent_start.record(config.home, "crash", exc, 1)
            return 1
        return 0
    if args.agent_command == "check":
        from .runtime import Runtime
        try:
            print(json.dumps(Runtime(config).check(), indent=2, default=str))
        except Exception as exc:  # noqa: BLE001 - the CLI reports any failure as its exit code
            print(f"Check failed: {type(exc).__name__}: {exc}")
            return 1
        return 0
    agent = Agent(config)
    if args.agent_command == "enqueue":
        from .jobqueue import QueueFull
        try:
            result: object = agent.enqueue(args.env, args.entities, args.backfill, args.cascade, source="cli")
        except QueueFull as exc:
            agent.audit.record("agent_enqueue", "error", 0.0, {"env": args.env, "entities": args.entities,
                                                                "agent": config.name}, reason="refused", error=str(exc))
            print(f"Not queued: {exc}. Wait for the agent to work through its queue, or raise agent.max_queued.")
            return 1
        agent.audit.record(
            "agent_enqueue", "ok", 0.0, {"env": args.env, "entities": args.entities, "backfill": args.backfill,
                                         "cascade": args.cascade, "agent": config.name})
    elif args.agent_command == "requeue":
        by = f"{agent.audit.os_user or 'unknown'} (cli)"
        try:
            job = agent.queue.requeue(args.job_id, by)
        except (LookupError, ValueError) as exc:
            print(exc)
            return 1
        agent.audit.record("agent_requeue", "ok", 0.0, {"job_id": args.job_id, "agent": config.name}, who=by)
        result = {k: job[k] for k in ("id", "state", "attempts", "requeued_by")}
    elif args.agent_command == "prune":
        if args.days is not None and args.days < 0:
            print("--days: a number of at least 0")
            return 2
        days = config.queue_retention_days if args.days is None else args.days
        gone = agent.queue.prune(days, dry_run=args.dry_run)
        if not args.dry_run:
            agent.audit.record("agent_prune", "ok", 0.0, {"jobs": len(gone), "days": days, "agent": config.name})
        result = {"dry_run": args.dry_run, "older_than_days": days, "jobs": gone}
    else:
        result = agent.status()
    print(json.dumps(result, indent=2, default=str))
    return 0


def _backup(args: argparse.Namespace) -> int:
    from pathlib import Path

    from . import backup
    from .service import data_dir

    home = Path(args.agent_home) if args.agent_home else None
    if args.command == "backup":
        result = backup.create(Path(args.out), data_dir(), home)
        print(f"Saved {result['files']} files to {result['path']}")
        for item in result["cleaned"]:
            print(f"  {item['path']}: {item['removed']} left out")
        return 0
    if not args.yes:  # only shows what it would do: nothing changes
        try:
            print(backup.describe(backup.restore(Path(args.backup), data_dir(), home)), end="")
        except backup.BackupError as exc:
            print(exc)
            return 1
        return 0
    return _restore_audited(Path(args.backup), data_dir(), home)


def _restore_audited(zip_path: Path, folder: Path, home: Path | None) -> int:
    """restore --yes replaces this PC's data, so it always fails closed: a "started" line naming the backup
    file is written to this PC's audit log (the app's, Service.audit) before any file changes, and nothing
    is restored when it can't be; then how the restore ended, with how many audit entries the backup held that
    weren't restored (restore leaves the audit trails as they are). The person is this PC's account, marked
    (cli), as for the CLI's other audited commands."""
    import time

    from . import audit, backup

    log = audit.AuditLog(folder / "audit")
    who = f"{log.os_user or 'unknown'} (cli)"
    call = {"backup": str(zip_path), "agent_home": str(home) if home else ""}
    began = time.monotonic()
    try:
        log.record("backup_restore", "started", 0.0, call, who=who)
    except Exception as exc:  # noqa: BLE001 - any failure to write refuses the restore
        print("error: " + audit.NOT_RECORDED.format(error=f"{type(exc).__name__}: {exc}"))
        return 2

    def note(outcome: str, error: str = "", reason: str = "", **more: int) -> None:
        """How the restore ended: never changes what it did, as for the app's own calls."""
        try:
            log.record("backup_restore", outcome, time.monotonic() - began, dict(call, **more), who=who,
                       error=error, reason=reason)
        except Exception as exc:  # noqa: BLE001 - stderr says the line is missing
            print(f"audit: could not record backup_restore: {type(exc).__name__}: {exc}", file=sys.stderr)

    try:
        result = backup.restore(zip_path, folder, home, apply=True)
    except backup.BackupError as exc:
        note("error", error=str(exc), reason="refused")
        print(exc)
        return 1
    except BaseException as exc:
        note("error", error=f"{type(exc).__name__}: {exc}", reason="failed")
        raise
    left = result.get("audit_entries_not_restored", 0)
    note("ok", **({"audit_entries_not_restored": left} if left else {}))
    print(backup.describe(result), end="")
    return 0


def _smoke_test(args: argparse.Namespace) -> int:
    """0 every automated step passed, 1 one failed, 2 not started."""
    from pathlib import Path

    from . import app_settings, livetest, platformtest, smoketest
    from .auth import Authenticator
    from .fabric_api import FabricClient
    from .onelake import FileStore

    if args.dry_run:
        print("The smoke test will:")
        dry_platform = (lambda out: None) if args.platform else None
        dry_warehouse = (lambda out: None) if args.warehouse else None
        dry = smoketest.SmokeTest(args.workspace, None, None, Path(args.out), run_in_fabric=args.run_in_fabric,
                                  platform_test=dry_platform, warehouse_check=dry_warehouse)
        for step in dry.plan():
            print(f"  - {step}")
        if args.platform:
            print("The platform flows will:")
            for step in platformtest.PlatformTest(args.workspace, None, lambda: "", dry.dir / "platform",
                                                  client=lambda ws, fid: None, run_id=dry.run_id,
                                                  upgrade=args.platform_upgrade, keep=args.platform_keep).plan():
                print(f"  - {step}")
        if args.warehouse:
            from . import warehouse_livecheck
            check = warehouse_livecheck.WarehouseCheck(args.workspace, args.warehouse, None, None,
                                                       dry.dir / "warehouse", run_id=dry.run_id)
            print("The warehouse check will:")
            for step in check.plan():
                print(f"  - {step}")
            for problem in warehouse_livecheck.problems(check.cases, check.scratch):
                print(f"  ! Refused before connecting: {problem}")
        print("The live test it runs will:")
        for step in livetest.LiveTest(args.workspace, None, None, None, Path(args.out), bad_token_files=object(),
                                      extra=set(livetest.ALL_CHECKS), run_in_fabric=args.run_in_fabric).plan():
            print(f"  - {step}")
        print("Dry run: nothing was signed in to, created or written.")
        return 0
    client_id = app_settings.value("client_id")
    tenant = app_settings.value("sign_in_tenant")
    credential = Authenticator(client_id, **_sign_in_options(args, tenant))
    fabric = FabricClient(credential.fabric_token)

    def live(out: Path) -> livetest.LiveTest:
        return livetest.LiveTest(args.workspace, fabric, FileStore(credential.storage_token), credential, out,
                                 protected_ids=livetest.policy_workspace_ids(), extra=set(livetest.ALL_CHECKS),
                                 run_in_fabric=args.run_in_fabric)

    def platform(out: Path) -> platformtest.PlatformTest:
        from .auth import EXECUTE_SCOPES, TENANT_READ_SCOPES
        from .central.client import FabricPlatform
        from .fabric_api import FabricClient
        execute = lambda: credential._token(EXECUTE_SCOPES)  # noqa: E731 - UDF_Platform runs as the signed-in person
        return platformtest.PlatformTest(args.workspace, fabric, execute, out,
                                         client=lambda ws, fid: FabricPlatform(execute, ws, fid),
                                         user=lambda: credential.signed_in_user() or "",
                                         protected_ids=livetest.policy_workspace_ids(), upgrade=args.platform_upgrade,
                                         keep=args.platform_keep,
                                         pause=None if args.yes else lambda text: input(f"{text}\n"),
                                         # Flow 19 reads Fabric's domains with Tenant.Read.All; skipped on a 401/403.
                                         domains=lambda: FabricClient(
                                             lambda: credential._token(TENANT_READ_SCOPES)).list_admin_domains())

    def warehouse(out: Path) -> object:
        from . import warehouse as wh
        from . import warehouse_livecheck

        def connect() -> object:
            end = wh.resolve(fabric, {"workspace_id": args.workspace, "item_id": args.warehouse, "kind": "warehouse"})
            return wh.open_connection(end.server, end.database, credential.warehouse_token)
        return warehouse_livecheck.WarehouseCheck(args.workspace, args.warehouse, fabric, connect, out,
                                                  protected_ids=livetest.policy_workspace_ids())

    test = smoketest.SmokeTest(args.workspace, credential, fabric, Path(args.out), live_test=live,
                               run_in_fabric=args.run_in_fabric, client_id=client_id,
                               platform_test=platform if args.platform else None,
                               warehouse_check=warehouse if args.warehouse else None,
                               progress=lambda line: print(line, flush=True))
    print("The smoke test will:")
    for step in test.plan():
        print(f"  - {step}")
    if not args.yes and input("Run it? [y/N] ").strip().lower() not in ("y", "yes"):
        print("Not run.")
        return 2
    result = test.run()
    print(smoketest.summary(result))
    print("\n".join(result["files"]))
    return 1 if result["outcome"] == "failed" else 0


def _parity_check(args: argparse.Namespace) -> int:
    """Runs the parity cases on this PC. Exit 2 for a case file or argument that isn't valid, else 0: a
    difference is a finding the records report, not a failure of the run."""
    from . import parity_harness
    if args.on:
        return _parity_check_remote(args)
    if args.connection or args.approve:
        print("--connection and --approve go with --on snowflake or --on databricks. Add --on, or leave them out "
              "to run on this PC.", file=sys.stderr)
        return 2
    try:
        records = parity_harness.run(case_id=args.case, dialect=args.dialect)
    except parity_harness.CaseError as exc:
        print(exc, file=sys.stderr)
        return 2
    if args.out:
        print(f"Records written to {parity_harness.write(records, Path(args.out))}", file=sys.stderr)
    if args.json:
        print(json.dumps(records, indent=2))
        return 0
    for r in records:
        print(f"{r['case']:<20} {r['engine']['dialect']:<11} {r['outcome']}")
    print("Evidence level: local. These runs can't mark a platform Verified.")
    return 0


def _parity_connection(key: str) -> tuple[dict[str, Any], dict[str, Any], str]:
    """(connection, execution policy, profile name) for a Settings > Connections key. Reads files only."""
    return Service(headless=True)._connection(key)


def _parity_adapter(platform: str) -> Any:
    """The engine adapter a run on ``platform`` opens its session with (tests put a fake here)."""
    from .engines import databricks_sql, snowflake_warehouse
    return databricks_sql.DatabricksSqlAdapter() if platform == "databricks" else snowflake_warehouse.SnowflakeSqlAdapter()


def _parity_check_remote(args: argparse.Namespace) -> int:
    """Runs the parity cases on a platform's warehouse, read-only, with an approval the way engines take one
    (ADR-003). Exit 2 when refused or not started, else 0."""
    import getpass

    from . import parity_harness, parity_remote
    from .engines import authorization as auth
    from .engines import registry
    from .engines.contract import SessionConfig, Unsupported
    from .engines.databricks_auth import DatabricksAuthError
    from .engines.databricks_sql import DatabricksError
    from .engines.snowflake_auth import SnowflakeAuthError
    from .engines.snowflake_remote import SnowflakeError

    platform = args.on
    dialect, engine, _connector = parity_remote.PLATFORMS[platform]
    label = platform.capitalize()
    if args.dialect not in (None, dialect):
        print(f"A run on {label} runs the {dialect} statements. Leave out --dialect, or set it to {dialect}.",
              file=sys.stderr)
        return 2
    if not args.connection:
        print(f"Name the {label} connection with --connection. Settings > Connections lists them.", file=sys.stderr)
        return 2
    try:
        conn, policy, profile = _parity_connection(args.connection)
    except ValueError as exc:
        print(f"{exc} Check the name in Settings > Connections.", file=sys.stderr)
        return 2
    if conn.get("platform") != platform:
        print(f"That connection is for {conn.get('platform') or 'another platform'}, not {label}. Pick a {label} "
              "connection.", file=sys.stderr)
        return 2
    if platform == "databricks":
        target = str((conn.get("compute") or {}).get("warehouse_id") or "")
        options: dict[str, Any] = {"connection": conn, "warehouse_id": target}
    else:
        from .engines.snowflake_warehouse import target_for
        warehouse = str(conn.get("warehouse") or "")
        target = target_for(conn, warehouse) if warehouse else ""
        options = {"connection": conn}
    if not target:
        print("The connection names no warehouse. Add one to it in Settings > Connections.", file=sys.stderr)
        return 2
    try:
        approval = auth.from_policy(policy, profile, engine, target)
    except (auth.RemoteNotAuthorized, ValueError) as exc:   # ValueError: an unknown remote_compute mode
        print(f"{exc} Nothing was sent.", file=sys.stderr)
        return 2
    if approval is None and args.approve:
        approval = auth.confirmed(engine, target, getpass.getuser())
    if approval is None:
        print(f"A live run on {label} needs an approval, because it may resume or start a warehouse that bills. "
              f"Nothing was sent. Run this again with --approve, or allow {engine} in the profile's execution "
              f"policy.", file=sys.stderr)
        return 2
    adapter = _parity_adapter(platform)
    try:
        records = parity_remote.run_remote(
            platform, lambda: adapter.open_session(SessionConfig("parity-check", options=options), approval),
            case_id=args.case, authorization=approval)
    except parity_harness.CaseError as exc:
        print(exc, file=sys.stderr)
        return 2
    except (auth.RemoteNotAuthorized, Unsupported, DatabricksError, DatabricksAuthError, SnowflakeError,
            SnowflakeAuthError) as exc:
        print(f"The run didn't start. {exc}", file=sys.stderr)
        return 2
    if args.out:
        print(f"Records written to {parity_harness.write(records, Path(args.out))}", file=sys.stderr)
    if args.json:
        print(json.dumps(records, indent=2))
        return 0
    for r in records:
        print(f"{r['case']:<20} {r['engine']['dialect']:<11} {r['outcome']}")
    if not records:
        print(f"No case has a {dialect} statement to run. Pick another --case.", file=sys.stderr)
        return 0
    level = records[0]["evidence_level"]
    print(f"Evidence level {level} on {registry.get(engine).label}." + (
        " Only a matching live run can mark an area Verified." if level == "live" else
        " These runs were against a fake, so they can't mark a platform Verified."))
    return 0


def _env_drift(args: argparse.Namespace) -> int:
    """0 no drift, 1 drift, 2 the item couldn't be read."""
    from . import fabric_environment
    result = Service().environment_fabric_drift(args.workspace, args.environment, args.notebook)
    print(json.dumps(result, indent=2) if args.json else fabric_environment.summary(result))
    return 2 if result["status"] != "read" else 1 if result["drifted"] else 0


def _databricks_bundle_validate(args: argparse.Namespace) -> int:
    """databricks-bundle validate: the local checks (engines/databricks_bundle_check.py). 0 no errors,
    1 errors, 2 the folder isn't there. databricks-bundle pipelines prints each pipeline's datasets too."""
    from pathlib import Path

    from .engines.databricks_bundle_check import pipelines
    from .engines.databricks_bundle_check import validate as check_bundle

    folder = Path(args.folder).resolve()
    if not folder.is_dir():
        print(f"{folder} isn't a folder.")
        return 2
    if args.databricks_bundle_command == "pipelines":
        return _databricks_bundle_pipelines(folder, pipelines(folder), args.json)
    findings = check_bundle(folder)
    errors = sum(f.severity == "error" for f in findings)
    if args.json:
        print(json.dumps({"folder": str(folder), "findings": [f.to_dict() for f in findings]}, indent=2))
    else:
        for f in findings:
            where = folder / f.file
            print(f"{where}:{f.line or 1}:{f.column or 1}: {f.severity}: {f.path or '(file)'}: {f.message}")
        warnings = len(findings) - errors
        print(f"{errors} error{'' if errors == 1 else 's'}, {warnings} warning{'' if warnings == 1 else 's'} "
              "(checked on this PC; not databricks bundle validate)")
    return 1 if errors else 0


def _databricks_bundle_pipelines(folder: object, result: dict[str, typing.Any], as_json: bool) -> int:
    """0 no errors, 1 errors."""
    errors = sum(f["severity"] == "error" for f in result["findings"])
    if as_json:
        print(json.dumps({"folder": str(folder), **result}, indent=2))
        return 1 if errors else 0
    if not result["pipelines"]:
        print("No pipeline in this bundle has source files on this PC.")
    for path, graph in result["pipelines"].items():
        print(path)
        for d in graph["datasets"]:
            print(f"  {d['kind']} {d['name']}  ({d['file']}:{d['line']})")
        for f in graph["flows"]:
            if not f["default"]:
                print(f"  flow {f['name']} into {f['target']}  ({f['file']}:{f['line']})")
        outside = sorted({r["name"] for r in graph["reads"] if not r["defined_here"]})
        if outside:
            print(f"  reads from outside this pipeline: {', '.join(outside)}")
    print(f"{errors} error{'' if errors == 1 else 's'} (databricks-bundle validate lists them)")
    return 1 if errors else 0


DL_NAME_CHARS = 120  # a table name or path from the model or the command line is printed cut to this
DL_MAX_HORIZON = 3650
_DL_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_DL_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]+:")  # abfss:, https:, file:...; one letter is a Windows drive
_DL_EXIT = {"within": 0, "will": 1, "might": 1, "not_checked": 2}


def _dl_cap(text: str) -> str:
    """Model or command-line text as one printable line of at most DL_NAME_CHARS."""
    text = _DL_CONTROL.sub("?", text)
    return text if len(text) <= DL_NAME_CHARS else text[:DL_NAME_CHARS - 1] + "…"


def _dl_local(raw: str, what: str) -> Path:
    """A path on this PC, or ValueError for a URI or a network share: this command reads no network."""
    if _DL_SCHEME.match(raw) or raw[:2] in ("//", "\\\\"):
        raise ValueError(f"{what} {_dl_cap(raw)} isn't a path on this PC. directlake-check reads only local files, "
                         "so copy the table or model to this PC first.")
    return Path(raw).expanduser().resolve()


def _dl_model(raw: str) -> dict[str, Any]:
    """The model at a TMDL folder (or its definition/ folder) or a model.bim file, as a parsed model.bim."""
    from . import tmdl
    from .model_ossie_service import _folder_bim

    path = _dl_local(raw, "The model")
    shown = _dl_cap(str(path))
    if path.is_dir():
        folder = path.parent if path.name == "definition" and not (path / "definition").is_dir() else path
        bim, _ = _folder_bim(folder, folder.name.removesuffix(".SemanticModel"), shown)
    elif path.is_file():
        if path.stat().st_size > tmdl.MAX_CHARS * 4:
            raise ValueError(f"{shown} is too large to read on this PC. Check that it's a semantic model's model.bim.")
        try:
            bim = json.loads(path.read_text(encoding="utf-8-sig"))
        except RecursionError:
            raise ValueError(f"{shown} is nested too deeply to be a semantic model. "
                             "Check that it's a semantic model's model.bim.") from None
        except UnicodeDecodeError:
            raise ValueError(f"{shown} isn't UTF-8 text, so the model can't be read.") from None
        except ValueError as exc:  # narrow: json's own error says where the JSON breaks
            raise ValueError(f"{shown} isn't valid JSON ({exc}), so the model can't be read.") from None
    else:
        raise ValueError(f"{shown} isn't a folder or file on this PC.")
    if not isinstance(bim, dict) or not isinstance(bim.get("model"), dict) or tmdl.too_deep(bim):
        raise ValueError(f"{shown} isn't a semantic model.")
    return bim


def _dl_tables(specs: list[str], tables: list[Any]) -> dict[str, Path]:
    """Each --table NAME=PATH as model table name -> local folder. NAME is the table's name, or the entity
    (schema.entity) its Direct Lake partition reads; a name with "=" in it splits at the "=" that names a table."""
    given: dict[str, Path] = {}
    for spec in specs:
        cuts = [i for i, ch in enumerate(spec) if ch == "="]
        if not cuts:
            raise ValueError(f"--table {_dl_cap(spec)} should be NAME=PATH.")
        name, raw, hits = spec[:cuts[0]], spec[cuts[0] + 1:], []
        for i in cuts:
            found = ([t for t in tables if t.name == spec[:i]]
                     or [t for t in tables if spec[:i] in (t.entity, f"{t.schema}.{t.entity}")])
            if found:
                name, raw, hits = spec[:i], spec[i + 1:], found
                break
        if not hits:
            raise ValueError(f"The model has no Direct Lake table named {_dl_cap(name)}.")
        path = _dl_local(raw, f"The table {_dl_cap(name)}")
        if not path.is_dir():
            raise ValueError(f"{_dl_cap(str(path))} (for {_dl_cap(name)}) isn't a folder on this PC.")
        for t in hits:
            given[t.name] = path
    return given


def _directlake_check(args: argparse.Namespace) -> int:
    """directlake-check: the Direct Lake fallback prediction for a model on this PC, from its definition and local
    Delta tables (model_directlake, through the same readers as the Semantic model tab's card). Reads no network,
    OneLake or Fabric. 0 within limits, 1 will or might fall back, 2 not checked or bad input."""
    from . import model_directlake as dl
    from . import model_directlake_service as mds
    from .redact import describe

    lim = dl.limits(args.sku)
    if lim is None:
        print(f"{_dl_cap(args.sku)} isn't a capacity SKU this check knows. Pick one of {', '.join(dl.SKUS)}.")
        return 2
    if not 1 <= args.horizon_days <= DL_MAX_HORIZON:
        print(f"--horizon-days takes a number of days from 1 to {DL_MAX_HORIZON}. Pick one in that range.")
        return 2
    try:
        bim = _dl_model(args.model)
        tables = dl.direct_lake_tables(bim)
        given = _dl_tables(args.table, tables)
    except (ValueError, OSError) as exc:  # narrow: a path, model or --table that can't be used; nothing was read
        print(_DL_CONTROL.sub("?", str(exc)))
        return 2
    if not tables:
        print("Not checked: the model has no Direct Lake tables. Point --model at a Direct Lake model.")
        return 2
    stats: dict[str, dl.TableStats | None] = {}
    where: dict[str, str] = {}
    unread: list[dict[str, str]] = []
    for t in tables:
        if t.name not in given:
            unread.append({"table": t.name, "reason": "No --table was given for it."})
            continue
        try:
            stats[t.name] = mds.table_stats(str(given[t.name]), None)
            where[t.name] = str(given[t.name])
        except Exception as exc:  # noqa: BLE001 - one table that can't be read doesn't stop the others
            unread.append({"table": t.name, "reason": describe(exc)})
    commits: dict[str, list[dl.Commit]] = {}
    per_table = min(mds.HISTORY_COMMITS, max(mds.MIN_HISTORY, mds.HISTORY_BUDGET // max(1, len(where))))
    for name, uri in where.items():
        if not stats.get(name):
            continue
        try:
            found = mds.history(uri, None, per_table)
        except Exception as exc:  # noqa: BLE001 - a table without history still gets today's verdict
            logging.getLogger(__name__).info("Delta history not read for the Direct Lake forecast: %s", describe(exc))
            continue
        if found is not None:
            commits[name] = found
    out = dl.check(bim, stats, lim)
    prediction = mds.predict_every_sku(bim, stats, commits, lim["sku"], horizon_days=args.horizon_days)
    model = prediction["model"]
    code = _DL_EXIT[model["verdict"]]
    if args.json:
        print(json.dumps({"model": str(Path(args.model).expanduser().resolve()), "sku": lim["sku"],
                          "horizon_days": args.horizon_days, "verdict": model["verdict"], "label": model["label"],
                          "exit_code": code, "unread": unread, "findings": out["findings"], "counts": out["counts"],
                          "prediction": prediction}, indent=2, default=str))
        return code
    for line in _dl_lines(prediction, out["counts"], unread):
        print(line)
    return code


def _dl_lines(prediction: dict[str, Any], counts: dict[str, int], unread: list[dict[str, str]]) -> list[str]:
    """The prediction as text: the verdict, the deciding table, a line a table, the capacity that fits, and what
    the prediction can't see. Every name in the engine's wording is cut to DL_NAME_CHARS."""
    from . import model_directlake as dl

    names = {s for r in prediction["tables"] for s in (r["table"], r["delta_table"]) if len(s) > DL_NAME_CHARS}

    def say(text: str) -> str:
        for n in sorted(names, key=len, reverse=True):
            text = text.replace(n, _dl_cap(n))
        return _DL_CONTROL.sub("?", text)

    def label(verdict: str) -> str:
        return prediction["will_label"] if verdict == "will" else dl.LABELS[verdict]

    model = prediction["model"]
    lines = [say(f"{model['label']}: {model['message']}")]
    if prediction["caveat"]:
        lines.append(prediction["caveat"])
    if model["table"]:
        lines.append(f"Deciding table: {_dl_cap(model['table'])}")
    why = {u["table"]: u["reason"] for u in unread}
    lines.append(f"Tables ({prediction['sku']}, forecast over {prediction['horizon_days']} days):")
    for r in prediction["tables"]:
        parts = [f"{label(r['status'])}."]
        if r["status"] == "not_checked":
            parts.append(r["reason"] + (f" {why[r['table']]}" if r["table"] in why else ""))
        fix = next((c["fix_text"] for c in r["checks"] if c["level"] in ("over", "near") and c.get("fix_text")), None)
        if r["forecast"]:
            parts.append(f"Forecast: {r['forecast']['message']}")
        if fix:
            parts.append(f"Fix: {fix}")
        lines.append(say(f"  {_dl_cap(r['table'])} ({_dl_cap(r['delta_table'])}): {' '.join(parts)}"))
    skus = prediction["skus"]
    none = "not known" if any(not r["read"] for r in prediction["tables"]) else "none"
    lines.append(f"Smallest capacity that fits: {skus['smallest_today'] or none} today, "
                 f"{skus['smallest_horizon'] or none} in {skus['horizon_days']} days.")
    if skus["every_sku"]:
        lines.append(say("On every capacity (a view, a missing table or endpoint security doesn't depend on it): "
                         + ", ".join(_dl_cap(t) for t in skus["every_sku"]) + "."))
    lines.append(dl.PREDICTED)
    lines.append("What this can't see from this PC:")
    lines += [say(f"  - {n}") for n in prediction["not_checked"]]
    if counts["fail"] or counts["warn"]:
        lines.append(f"Other checks: {counts['fail']} would fail, {counts['warn']} fall back or slow down "
                     "(--json lists them).")
    return lines


def _databricks_discover(args: argparse.Namespace) -> int:
    """0 every part read, 1 a part couldn't be read, 2 refused or not signed in."""
    from .engines import databricks_auth, databricks_discovery, databricks_sql

    if bool(args.profile) == bool(args.host):
        print("Name the workspace with either --profile <cli profile> or --host <url>.")
        return 2
    credential = {"method": "cli-profile", "profile": args.profile} if args.profile else {"method": "oauth-u2m"}
    connection = {"platform": "databricks", "host": args.host or "", "credential": credential}
    try:
        client = databricks_sql.Client(databricks_auth.provider_for(connection))
    except databricks_auth.DatabricksAuthError as exc:
        print(exc)
        return 2
    result = databricks_discovery.Discovery(client, catalogs=not args.no_catalogs).run()
    print(json.dumps(result, indent=2) if args.json else "\n".join(databricks_discovery.summary_lines(result)))
    if not result["signed_in"]:
        return 2
    return 0 if all(p["ok"] or p.get("skipped") for p in result["parts"].values()) else 1


def _live_test(args: argparse.Namespace) -> int:
    """0 every check passed, 1 a check failed, 2 refused or not started."""
    from pathlib import Path

    from . import livetest
    from .fabric_api import FabricClient
    from .onelake import FileStore

    if not args.workspace and not args.cleanup:
        print("Name the test workspace with --workspace <id>.")
        return 2
    extra = set(args.check) | (set(livetest.ALL_CHECKS) if args.all else set())
    if args.dry_run:
        print("The live test will:")
        for step in livetest.LiveTest(args.workspace, None, None, None, Path(args.out), bad_token_files=object(),
                                      extra=extra, run_in_fabric=args.run_in_fabric, bpa_model=args.bpa_model).plan():
            print(f"  - {step}")
        print("Dry run: nothing was signed in to, created or written.")
        return 0
    if args.agent_config:
        from . import agent_config, credentials
        credential = credentials.from_config(agent_config.load(args.agent_config).auth)
    else:
        from . import app_settings
        from .auth import Authenticator
        tenant = app_settings.value("sign_in_tenant")
        credential = Authenticator(app_settings.value("client_id"), **_sign_in_options(args, tenant))
    fabric = FabricClient(credential.fabric_token)
    if args.cleanup:
        result = livetest.cleanup_from_ledger(Path(args.cleanup), fabric, credential)
        print(json.dumps(result, indent=2))
        return 1 if result["left_behind"] else 0
    test = livetest.LiveTest(args.workspace, fabric, FileStore(credential.storage_token), credential, Path(args.out),
                             protected_ids=livetest.policy_workspace_ids(), extra=extra,
                             run_in_fabric=args.run_in_fabric, bpa_model=args.bpa_model)
    print("The live test will:")
    for step in test.plan():
        print(f"  - {step}")
    if not args.yes and input("Run it? [y/N] ").strip().lower() not in ("y", "yes"):
        print("Not run.")
        return 2
    result = test.run()
    print(livetest.summary(result))
    print("\n".join(result["files"]))
    return {"passed": 0, "failed": 1}.get(result["outcome"], 2)


def _live_test_databricks(args: argparse.Namespace) -> int:
    """0 every check passed, 1 a check failed, 2 refused or not started."""
    from pathlib import Path

    from . import dbx_livetest
    from .engines import databricks_auth, databricks_sql, dbconnect

    if not args.warehouse or bool(args.profile) == bool(args.host):
        print("Name the test SQL warehouse with --warehouse <id>, and either --profile <cli profile> or --host <url>.")
        return 2
    credential = {"method": "cli-profile", "profile": args.profile} if args.profile else {"method": "oauth-u2m"}
    connection = {"platform": "databricks", "host": args.host or "", "credential": credential}
    checks = dbx_livetest.pc_checks(connection)
    print("This PC:")
    for ok, what in checks:
        print(f"  {'ok ' if ok else 'NO '} {what}")
    if args.dry_run:
        print("The Databricks live test will:")
        for step in dbx_livetest.DatabricksLiveTest(connection, args.warehouse, None, None, None, Path(args.out),
                                                    cluster_id=args.cluster, stop_compute=args.stop_compute,
                                                    bad_token_client=object()).plan():
            print(f"  - {step}")
        print("Dry run: nothing was signed in to, started or written.")
        return 0
    if not all(ok for ok, _ in checks):
        print("Not run: fix the lines marked NO above first. Nothing was signed in to or started.")
        return 2
    try:
        tokens = databricks_auth.provider_for(connection)
    except databricks_auth.DatabricksAuthError as exc:
        print(exc)
        return 2
    connection["host"] = tokens.host
    client = databricks_sql.Client(tokens)
    sql = databricks_sql.DatabricksSqlAdapter(client_for=lambda conn: databricks_sql.Client(tokens))
    connect = dbconnect.DatabricksConnectAdapter() if args.cluster else None
    test = dbx_livetest.DatabricksLiveTest(connection, args.warehouse, tokens, client, sql, Path(args.out),
                                           cluster_id=args.cluster, connect_adapter=connect,
                                           stop_compute=args.stop_compute)
    print("The Databricks live test will:")
    for step in test.plan():
        print(f"  - {step}")
    if not args.yes and input("Run it? It may start the warehouse or cluster, which bills DBUs. [y/N] ").strip().lower() \
            not in ("y", "yes"):
        print("Not run.")
        return 2
    result = test.run()
    print(dbx_livetest.summary(result))
    print("\n".join(result["files"]))
    return {"passed": 0, "failed": 1}.get(result["outcome"], 2)


def _path_arg(args: argparse.Namespace) -> str:
    """The file an `nb` command names: its argument, or the variable --path-from-env names (VS Code's
    tasks pass ${file} that way, so cmd.exe never reads a name such as a&b.ipynb)."""
    import os

    raw = os.environ.get(args.path_from_env, "") if args.path_from_env else (args.path or "")
    if not raw:
        print("Name an .ipynb file" + (f": {args.path_from_env} isn't set." if args.path_from_env else "."), file=sys.stderr)
    return raw


def _nb_open(args: argparse.Namespace) -> int:
    """Asks Windows to open a kratosforge:// link for the file; the app shows it (deep_link.rs)."""
    import os
    from pathlib import Path
    from urllib.parse import quote

    raw = _path_arg(args)
    if not raw:
        return 2
    path = Path(raw).resolve()
    if path.suffix.lower() != ".ipynb" or not path.is_file():
        print(f"{path} isn't an .ipynb file.", file=sys.stderr)
        return 2
    link = "kratosforge://notebook?path=" + quote(path.as_posix(), safe="")
    if args.print or os.name != "nt":
        print(link)
        return 0
    os.startfile(link)  # type: ignore[attr-defined]  # Windows only
    return 0


def _blocks(args: argparse.Namespace) -> int:
    """Forge Blocks (forge_blocks): list, show, generate, verify and save. Nothing reaches a platform."""
    from pathlib import Path

    from . import forge_blocks as fb

    def config() -> dict:
        text = args.config
        if text.startswith("@"):
            text = Path(text[1:]).read_text(encoding="utf-8")
        value = json.loads(text)
        if not isinstance(value, dict):
            raise ValueError("--config must be a JSON object, like --config '{\"source\": \"customers\"}'")
        return value

    try:
        if args.blocks_command == "list":
            items = fb.search(args.search, args.category)
            if args.json:
                print(json.dumps(items, indent=2))
                return 0
            for b in items:
                shown = ", ".join(f"{e} ({_compat_word(fb, b['compatibility'][e])})" for e in b["engines"])
                print(f"{b['id']:<34} {b['name']}  [{shown}]")
            return 0
        if args.blocks_command == "matrix":
            if args.block:
                print(json.dumps(fb.portability(args.block), indent=2))
                return 0
            rows = fb.matrix()
            if args.json:
                print(json.dumps(rows, indent=2))
                return 0
            plats = list(fb.PLATFORMS)
            print(f"{'block':<34} " + " ".join(f"{fb.PLATFORMS[p]:<17}" for p in plats).rstrip())
            for r in rows:
                print(f"{r['id']:<34} " + " ".join(f"{r[p]:<17}" for p in plats).rstrip())
            print("verified = a recorded test run passed there. unverified = the code is written for it but no run "
                  "is recorded yet.")
            return 0
        if args.blocks_command == "show":
            print(json.dumps(fb.describe(args.block), indent=2))
            return 0
        if args.blocks_command in ("generate", "save"):
            gen = fb.generate(args.block, config(), args.engine)
            if args.blocks_command == "save":
                from .forge_blocks import library
                saved = library.save(Path(args.folder), library.from_generated(gen, args.name, origin="cli"))
                print(f"Saved {saved['name']} as {saved['id']} (version {saved['version']}) in {args.folder}")
                return 0
            print(json.dumps(gen, indent=2) if args.json else gen["code"], end="" if not args.json else "\n")
            return 0
        if args.blocks_command == "compose":
            return _blocks_compose(args)
        if args.blocks_command == "library":
            from .forge_blocks import library
            for a in library.list_assets(Path(args.folder), args.search):
                flags = " ".join(f for f, on in (("favorite", a.get("favorite")), ("customized", a.get("customized")),
                                                 ("update available", a.get("upgrade_available")),
                                                 ("untrusted", a.get("trusted") is False), ("damaged", a.get("damaged")),
                                                 ("not read (listing size limit)", a.get("unread"))) if on)
                version = f"v{a['version']}" if a.get("version") else ""
                print("  ".join(str(x) for x in (a["id"], a.get("name"), version, a.get("block") or "", flags) if x))
            return 0
        if args.blocks_command == "verify":
            from .forge_blocks import verify as fv
            ids = [args.block] if args.block else [b["id"] for b in fb.catalog()]
            engines: list[str] = args.engine or ["polars", "duckdb", "pyspark"]
            results: list[dict] = []
            bad = 0
            for block_id in ids:
                for engine in engines:
                    if engine not in fb.get(block_id).templates:
                        continue
                    try:
                        r = fv.verify(block_id, engine)
                    except fv.Unavailable as exc:
                        if args.engine:
                            print(f"{engine}: {exc}")
                            bad += 1
                        continue
                    results.append(r)
                    if r["failures"]:
                        bad += 1
                        print(f"FAIL {block_id} {engine} ({r['engine_version']})")
                        for test, problems in r["failures"].items():
                            for problem in problems:
                                print(f"  {test}: {problem}")
                    else:
                        print(f"ok   {block_id} {engine} ({r['engine_version']}, {r['tests']} tests)")
            if args.record:
                import datetime as dt
                from .jsonfile import write_text
                path = Path(args.record)
                existing = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
                write_text(path, json.dumps(fv.record(results, existing, dt.date.today().isoformat()), indent=2) + "\n", newline="\n")
                print(f"Recorded {len(results)} runs in {path}")
            return 1 if bad else 0
    except (KeyError, ValueError, OSError) as exc:
        print(exc.args[0] if isinstance(exc, KeyError) and exc.args else exc)
        return 2
    return 2


def _compat_word(fb: Any, rows: dict) -> str:
    """The best status an engine has on any runtime, as one word."""
    statuses = [r["status"] for r in rows.values()]
    for word in fb.STATUSES:
        if word in statuses:
            return f"{word} on {sum(1 for s in statuses if s == word)} of {len(statuses)}" if word == "verified" else word
    return "unverified"


def _blocks_compose(args: argparse.Namespace) -> int:
    """blocks compose: a recipe file to a notebook (printed code, or a new .ipynb file)."""
    from pathlib import Path

    from .forge_blocks import recipe as fr
    from .jsonfile import long_path_named
    from .notebook import to_ipynb

    path = Path(args.recipe)
    if not path.is_file():
        print(f"{path} isn't a file. Check the recipe's path.")
        return 2
    if path.stat().st_size > 1024 * 1024:
        print(f"{path} is larger than 1 MB. A recipe is a short list of block settings, so check it's the right file.")
        return 2
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (ValueError, UnicodeDecodeError, RecursionError) as exc:
        print(f"{path} isn't valid JSON ({type(exc).__name__}). Fix the file and try again.")
        return 2
    if isinstance(data, dict) and args.engine:
        data["engine"] = args.engine
    try:
        nb = fr.compose(data)
    except fr.RecipeError as exc:
        print("The recipe can't be composed:")
        for where, what in exc.problems.items():
            for line in what:
                print(f"  {where}: {line}")
        return 1
    for w in nb["warnings"]:
        print(f"Note: {w}")
    if not args.out:
        print("\n\n".join(c["source"].rstrip("\n") for c in nb["cells"] if c["type"] == "code"))
        return 0
    out = Path(args.out)
    if out.suffix != ".ipynb":
        print("The new notebook's name must end in .ipynb. Add it and try again.")
        return 2
    text = json.dumps(to_ipynb(nb["cells"], None), indent=1) + "\n"
    try:
        with long_path_named(out), open(out, "x", encoding="utf-8", newline="\n") as f:  # "x": never replaces a file
            f.write(text)
    except FileExistsError:
        print(f"{out} already exists. Pick a new name.")
        return 2
    print(f"Created {out}: {len(nb['steps'])} steps for {nb['engine']}. Nothing has run yet.")
    return 0


def _templates(args: argparse.Namespace) -> int:
    """Enterprise notebook templates (notebook_templates): list, copy, check and hand over."""
    from pathlib import Path

    from . import notebook_templates as nt
    from .jsonfile import write_text

    if args.templates_command == "list":
        for t in nt.catalog():
            print(f"{t['platform']:<11} {t['kind']:<15} {t['title']}: {t['description']} (v{t['version']})")
        return 0
    if args.templates_command == "new":
        out = Path(args.out)
        if out.suffix != ".ipynb":
            print("The new notebook's name must end in .ipynb")
            return 2
        if out.exists():
            print(f"{out} already exists; pick a new name")
            return 2
        write_text(out, nt.path(args.platform, args.kind).read_text(encoding="utf-8"), newline="\n")
        print(f"Created {out}. Fill in its Parameters cell; leave the cells marked kratosforge:standard as they are.")
        return 0
    path = Path(args.path)
    try:
        nb = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(nb, dict) or not isinstance(nb.get("cells"), list):
            raise ValueError("it isn't a Jupyter notebook (.ipynb) file")
    except (OSError, UnicodeDecodeError, ValueError, RecursionError) as exc:
        print(f"Can't read {path}: {exc}")
        return 2
    if args.templates_command == "check":
        result = nt.check(nb)
        if args.json:
            print(json.dumps(result, indent=2, default=str))
        elif result["status"] == "not-a-template":
            print(f"{path}: not made from a template, so it is domain-owned")
        else:
            label = {"conforms": "conforms: the enterprise can support it",
                     "domain-owned": "domain-owned: the domain supports it"}[result["status"]]
            print(f"{path}: {result['template']} {result['version']} for {result['platform']}, {label}")
            for change in result["changes"]:
                print(f"  - {change}")
            if result.get("warning"):
                print(f"  ! {result['warning']}")
            if result["upgrade_available"]:
                print(f"  Version {result['latest_version']} of the template is out; copy it and carry your parameters over.")
        return 0 if result["status"] == "conforms" else 1
    try:
        if args.templates_command == "handover":
            updated, record = nt.handover(nb, args.domain, args.owner, name=path.stem)
            record_path = path.with_name(f"{path.stem}.handover.json")
            write_text(record_path, json.dumps(record, indent=2) + "\n", newline="\n")
            print(f"Handover requested. Send {record_path.name} with the notebook to the enterprise.")
        else:
            record_path = Path(args.record) if args.record else path.with_name(f"{path.stem}.handover.json")
            try:
                record = json.loads(record_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, ValueError) as exc:
                print(f"Can't read the handover record {record_path}: {exc}")
                return 2
            updated = nt.accept(nb, args.by, record)
            print(f"{path.name} is now enterprise-managed.")
    except ValueError as exc:
        print(str(exc))
        return 1
    write_text(path, json.dumps(updated, indent=1, ensure_ascii=False) + "\n", newline="\n")
    return 0


def _ipynb_source_lines(text: str) -> list[list[int]]:
    """Where each cell's source lines sit in an .ipynb file's text, as 1-based file lines: one list per
    cell, one entry per line of code. Jupyter and VS Code write a source as a list with one string per
    line, so each line of code is a line of the file; a source written as one string is all on one line.
    It walks the file's JSON with the decoder, reading only the top-level "cells" and each cell's
    "source", wherever they come and whatever the other keys hold. What it can't follow gives []."""
    decoder = json.JSONDecoder()
    space = re.compile(r"[ \t\r\n]*")

    def skip(i: int) -> int:
        return space.match(text, i).end()  # type: ignore[union-attr]

    def expect(i: int, mark: str) -> int:
        i = skip(i)
        if not text.startswith(mark, i):
            raise ValueError(f"expected {mark!r} at {i}")
        return skip(i + 1)

    def value(i: int) -> int:  # where the JSON value at i ends
        return decoder.raw_decode(text, skip(i))[1]

    def items(i: int, close: str, read: typing.Callable[[int], int]) -> int:  # an array's or object's items, read(i) -> end
        i = skip(i)
        while not text.startswith(close, i):
            if i >= len(text):
                raise ValueError("the file ends inside the notebook")
            i = skip(read(i))
            if text.startswith(",", i):
                i = expect(i, ",")
        return i + 1

    mark = [0, 1]  # a position the walk has passed and its line, so counting lines stays linear in the file

    def line(i: int) -> int:  # the walk only moves forward
        mark[1] += text.count("\n", mark[0], i)
        mark[0] = i
        return mark[1]

    out: list[list[int]] = []

    def source(i: int) -> int:
        if text.startswith("[", i):
            # nbformat lets a list split the code anywhere: an entry may hold several lines, or end mid-line
            # and the next entry go on with it. Each line of code starts in some entry, on that entry's file line.
            ended = [True]  # the code so far ends with a line break, so the next entry starts a line

            def entry(j: int) -> int:
                part, end = decoder.raw_decode(text, j)
                if not isinstance(part, str):
                    raise ValueError("a source entry isn't text")
                here = line(j)
                starts = part.count("\n") - part.endswith("\n") + (1 if ended[0] else 0)
                if part:
                    out[-1].extend([here] * starts)
                    ended[0] = part.endswith("\n")
                return end
            return items(i + 1, "]", entry)
        found, end = decoder.raw_decode(text, i)
        out[-1].extend([line(i)] * (found.count("\n") + 1) if isinstance(found, str) else [])
        return end

    def member(on: dict[str, typing.Callable[[int], int]]) -> typing.Callable[[int], int]:
        def read(i: int) -> int:
            key, i = decoder.raw_decode(text, i)
            i = expect(i, ":")
            return on.get(key, value)(i)
        return read

    def cell(i: int) -> int:
        out.append([])
        return items(expect(i, "{"), "}", member({"source": source}))

    def cells(i: int) -> int:
        return items(expect(i, "["), "]", cell)

    try:
        items(expect(0, "{"), "}", member({"cells": cells}))
    except (ValueError, RecursionError):
        if out:
            out[-1] = []  # the cell it stopped in may be only partly read
    return out


def _nb_validate(args: argparse.Namespace) -> int:
    """Validate's code checks on one file (validate.check), printed the way VS Code's problem
    matcher in .vscode/tasks.json reads them (vscode_setup.PROBLEM_PATTERN). A finding about a line
    of a cell points at that line in the file (_ipynb_source_lines); any other points at the file's
    first line. The message names the cell and its line either way."""
    from pathlib import Path

    from . import validate
    from .notebook import from_ipynb
    from .service import data_dir

    raw = _path_arg(args)
    if not raw:
        return 2
    path = Path(raw).resolve()
    try:
        text = path.read_text(encoding="utf-8-sig")
        data = json.loads(text)
        if not isinstance(data, dict) or not isinstance(data.get("cells"), list):
            raise ValueError("it isn't a Jupyter notebook (.ipynb) file")
        nb = from_ipynb(data)
    except (OSError, UnicodeDecodeError, ValueError, AttributeError, TypeError, RecursionError) as exc:
        print(f"{path}:1:1: error: KratosForge can't read this notebook: {exc}")
        return 2
    try:
        observed = json.loads((data_dir() / "fabric_environment.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        observed = {}
    runs_on = args.runs_on or {"local": "pc", "fabric": "fabric"}.get(nb["compute"])
    from .notebook import check_notebook_name

    from .notebook_resources import folder_for

    def sibling(name: str) -> dict:  # %run Name: the notebook next to this file, as in the app's folder
        other = from_ipynb(json.loads((path.parent / f"{check_notebook_name(name)}.ipynb").read_text(encoding="utf-8-sig")))
        return {"cells": other["cells"], "lakehouse": other["lakehouse"]}

    resources = folder_for(path)  # <name>.resources beside the file, where %run -b finds its files
    result = validate.check(nb["cells"], nb["lakehouse"], runs_on, observed, load=sibling,
                            resources=str(resources) if resources.is_dir() else None)
    if args.json:
        print(json.dumps({"path": str(path), "runs_on": runs_on} | result, indent=2, default=str))
    else:
        where = _ipynb_source_lines(text)
        for f in result["findings"]:
            title = f["title"] + (f" (line {f['line']})" if f.get("line") else "")
            if f.get("cell") and not title.startswith(f"Cell {f['cell']}"):
                title = f"Cell {f['cell']}: {title}"
            message = " ".join(t for t in (title + ".", f["text"], f["fix"]) if t)
            lines = where[f["cell"] - 1] if f.get("cell") and f["cell"] <= len(where) else []
            line = lines[f["line"] - 1] if f.get("line") and 0 < f["line"] <= len(lines) else 1
            print(f"{path}:{line}:1: {f['severity']}: {' '.join(message.split())}")
        c = result["counts"]
        print(f"{c.get('error', 0)} errors, {c.get('warning', 0)} warnings, {c.get('info', 0)} notes"
              + ("" if runs_on else " (Runs on isn't set, so what stops either place is a warning)"))
    return 1 if result["counts"].get("error") else 0


def unexcepted_errors(result: dict) -> list[dict]:
    """The Error-severity findings no active exception covers: what fails a CI job."""
    return [f for p in result["policies"] if p["status"] != "excepted" for f in p["findings"]
            if f.get("severity") == "Error" and not f.get("excepted")]


def _ci_check(args: argparse.Namespace) -> int:
    """ci check (PB-145): the checks a pull request gates on, read from files on the runner, as one report.
    0 every check passed, 1 one failed, 2 one couldn't check (or there was nothing to check)."""
    from . import ci

    if args.max_age is not None and not 0 <= args.max_age < float("inf"):
        print("--max-age: a number of days, at least 0")
        return 2
    expect = args.expect_sha256 or os.environ.get("KRATOSFORGE_POLICY_PACKAGE_SHA256", "")
    run_governance = bool(args.package or args.require_pin or expect.strip())
    if not (args.project or args.deploy_env):
        print("Nothing to check: give --project (save gate, tests and governance) or --deploy-env (a deploy plan).")
        return 2
    if run_governance and not args.project:
        print("Governance checks a metadata project: give --project too.")
        return 2
    policy, code = args.part in ("all", "policy"), args.part in ("all", "code")
    if args.compare_workspace and not (args.deploy_env and args.workspace_id.strip() and policy):
        print("--compare-workspace compares the deploy plan with a workspace: give --deploy-env and --workspace-id, "
              "and run it in the policy part.")
        return 2
    if args.compare_workspace and code:
        print("--compare-workspace signs in, so run it with --part policy, in a job that runs none of the pull "
              "request's code.")
        return 2
    if args.part == "code" and not args.project:
        print("--part code runs the project's save gate and tests: give --project.")
        return 2
    checks: list[dict[str, Any]] = []
    folder = ""
    fabric: Any = None
    if args.project:
        folder = str(Path(args.project).resolve())
        if not (Path(folder) / "layers.toml").exists():
            print(f"{folder} isn't a metadata project folder (it has no layers.toml).")
            return 2
    if policy:
        # The policy part imports none of the project's Python: the pull request's code can't reach it.
        ci.drop_working_folder()
        if run_governance:
            try:
                project = ci.open_project_without_its_code(folder)
            except Exception as exc:  # noqa: BLE001  # silent-ok: reported as the run's refused check, with the error named
                checks.append(ci.refused("project", exc))
            else:
                checks.append(ci.guarded("governance", lambda: ci.governance(
                    lambda: _ci_governance(project, args, expect), unexcepted_errors)))
        if args.deploy_env:
            fabric = ci.fabric_reader() if args.compare_workspace else None
            checks.append(ci.guarded("deploy_plan", lambda: ci.deploy_plan(
                Path(args.repo).resolve(), args.deploy_folder, args.deploy_env, args.workspace_id.strip(),
                args.workspace_name.strip(), fabric=fabric, compare=args.compare_workspace)))
    if code and folder:
        # Last, and in a child process: the save gate and the tests import the pull request's code.
        checks += ci.code_checks(folder)
    rep = ci.report(checks, folder, signed_in=bool(fabric is not None and fabric.signed_in()))
    print(json.dumps(rep, indent=2, default=str) if args.json else "\n".join(ci.text(rep)))
    if args.report:
        try:
            from . import jsonfile

            jsonfile.write_text(Path(args.report), json.dumps(rep, indent=2, default=str) + "\n", newline="\n")
        except OSError as exc:  # the pipeline keeps a report it was promised: without it, the run can't pass
            print(f"--report: couldn't write {args.report} ({exc.strerror or exc}), so the run is refused (exit 2).",
                  file=sys.stderr)
            return 2
    return int(rep["exit_code"])


def _ci_governance(project: Any, args: argparse.Namespace, expect: str) -> dict[str, Any]:
    """governance check from the package, as `governance check` runs it, for ci check's project."""
    if args.require_pin and not expect.strip():
        raise LookupError("--require-pin: no SHA-256 to check the package against. Set --expect-sha256 or "
                          "KRATOSFORGE_POLICY_PACKAGE_SHA256.")
    service = Service(headless=True)
    service._project = lambda: project  # type: ignore[method-assign]  # this command's project, not the app's
    result = service.governance_check_from_package(package=args.package or "", expect_sha256=expect,
                                                   max_age_days=args.max_age)
    return dict(result) | {"pinned": bool(expect.strip())}


def _governance(args: argparse.Namespace) -> int:
    """governance check: 0 nothing fails, 1 an Error finding isn't excepted, 2 refused (no project, or no usable
    package). It reads only the package and the project's files; it calls no platform, Fabric or OneLake.
    governance package: takes the package from the platform (the one subcommand here that reads it)."""
    from pathlib import Path

    from .central.policy_package import PackageError
    from .meta import Project

    service = Service(headless=True)
    if args.project:
        folder = Path(args.project).resolve()
        if not (folder / "layers.toml").exists():
            print(f"{folder} isn't a metadata project folder (it has no layers.toml).")
            return 2
        project = Project(str(folder))
        service._project = lambda: project  # type: ignore[method-assign]  # this command's project, not the app's
    try:
        if args.governance_command == "package":
            out = service.governance_package_export(out=args.out or "")
            print(f"Took the policy package for {out['policies']} policies from {out['platform']}."
                  f"\nKept on this PC: {out['kept']}" + (f"\nWritten to: {out['file']}" if args.out else "")
                  + "\nPin it in CI with --expect-sha256 or KRATOSFORGE_POLICY_PACKAGE_SHA256:"
                  f"\nSHA-256: {out['sha256']}")
            return 0
        if args.max_age is not None and not 0 <= args.max_age < float("inf"):  # refuses nan and inf too
            print("--max-age: a number of days, at least 0")
            return 2
        expect = args.expect_sha256 or os.environ.get("KRATOSFORGE_POLICY_PACKAGE_SHA256", "")
        if args.require_pin and not expect.strip():
            print("--require-pin: no SHA-256 to check the package against. Set --expect-sha256 or "
                  "KRATOSFORGE_POLICY_PACKAGE_SHA256.")
            return 2
        result = service.governance_check_from_package(package=args.package or "", expect_sha256=expect,
                                                       max_age_days=args.max_age)
        result["pinned"] = bool(expect.strip())
    except (PackageError, LookupError) as exc:
        print(exc)
        return 2
    errors = unexcepted_errors(result)
    if args.json:
        print(json.dumps(result | {"unexcepted_errors": len(errors)}, indent=2, default=str))
        return 1 if errors else 0
    print(result["package_note"])
    if not result["pinned"]:
        print("Not pinned: the package's SHA-256 wasn't checked against an expected one, so an edited package "
              "would be used. Pin it in CI with --expect-sha256 and --require-pin.")
    for p in result["policies"]:
        print(f"{p['status'].replace('_', ' ')}: {p['name']} ({p['id']} v{p['version']}, {p['enforcement']})"
              + (f" {p['passed']} of {p['checked']} pass" if p["status"] == "pass" else ""))
        for f in p["findings"] + p["unknown"]:
            kind = "unknown" if f.get("outcome") == "unknown" else f.get("severity", "")
            print(f"  {kind}: {f.get('object')}: {f.get('description')} ({f.get('rule_id')})"
                  + (f" [{f['excepted']}]" if f.get("excepted") else ""))
        if p.get("note"):
            print(f"  {p['note']}")
    for x in result["problems"]:
        print(f"note: {x}")
    c = result["counts"]
    print(f"{result['project']}: {c['to_look_at']} to look at, {c['unknown']} unknown, {c['excepted']} excepted; "
          f"{c['passing']} of {c['policies']} policies pass. {len(errors)} Error findings aren't excepted.")
    return 1 if errors else 0


def _pipeline(args: argparse.Namespace) -> int:
    from .pipeline_service import PipelineMixin

    svc = PipelineMixin()
    if args.pipeline_command == "export":
        result = svc.pipeline_export(path=args.path, format=args.format)
        if result.get("ok") and "text" in result:
            print(result["text"])
            return 0
    elif args.pipeline_command == "inspect":
        result = svc.pipeline_inspect(path=args.path)
    elif args.pipeline_command == "run":
        return _pipeline_run(args)
    elif args.pipeline_command == "schedule":
        return _pipeline_schedule(args)
    elif args.pipeline_command == "activities":
        print(json.dumps(svc.pipeline_activity_registry(args.type), indent=2))
        return 0
    elif args.pipeline_command == "compat":
        result = svc.pipeline_compatibility(path=args.path)
        if not args.json and "summary" in result:
            for r in result["activities"]:
                planned = f" (planned: {r['planned']['classification']}, {r['planned']['stage']})" if r["planned"] else ""
                print(f"{r['classification']:<11} {r['name']} [{r['type']}]{planned}")
                for prop in r["properties"]:
                    print(f"{'':<11}   {prop['property']}: {prop['status']}")
            s = result["summary"]
            print(f"overall: {s['overall']}; runs on this PC: {'yes' if s['runs_on_this_pc'] else 'no'}; "
                  f"needs Fabric capacity: {len(s['needs_fabric_capacity'])} of {s['activities']} activities")
            if s["needs_fabric_capacity"]:
                print("these can't run on this PC yet, and Fabric meters every activity run"
                      + (f"; Fabric only: {', '.join(s['fabric_only'])}" if s["fabric_only"] else ""))
            from .orchestration.gotchas import CODES
            _print_fabric_differences([d for d in result["diagnostics"] if d["code"] in CODES])
            c = result["counts"]
            print(f"{c['error']} errors, {c['warning']} warnings, {c.get('info', 0)} notes")
            return 0 if result["ok"] else 1
    else:
        result = svc.pipeline_validate(path=args.path)
        for d in result["diagnostics"]:
            where = f" [{d['activity']}]" if d.get("activity") else ""
            print(f"{d['severity']}: {d['code']}{where} at {d['path']}: {d['message']}")
        c = result["counts"]
        print(f"{c['error']} errors, {c['warning']} warnings, {c.get('info', 0)} notes")
        return 0 if result["ok"] else 1
    print(json.dumps(result, indent=2, default=str))
    return 0 if result.get("ok") else 1


def _pipeline_schedule(args: argparse.Namespace) -> int:
    def pairs(items: list[str], flag: str) -> dict[str, str]:
        bad = [item for item in items if "=" not in item]
        if bad:
            raise ValueError(f"{flag} takes NAME=VALUE (got {bad[0]!r})")
        return dict(item.partition("=")[::2] for item in items)

    try:
        mocks = {}
        if args.mocks:
            with open(args.mocks, encoding="utf-8") as f:
                mocks = json.load(f)
        target = {"kind": "pipeline", "path": os.path.abspath(args.path), "parameters": pairs(args.param, "--param"),
                  "mocks": mocks, "notebooks": pairs(args.notebook, "--notebook"),
                  "sql_projects": pairs(args.sql_project, "--sql-project"),
                  "read_lakehouses": args.read_lakehouse, "workspace_id": args.workspace or ""}
        schedule = ({"kind": "cron", "every_minutes": args.every_minutes} if args.every_minutes else
                    {"kind": "weekly" if args.weekday else "daily", "times": args.at, "weekdays": args.weekday})
        added = Service().add_pc_schedule(target, schedule)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}")
        return 2
    item = added["schedule"]
    print(f"Scheduled {item['target']['name']} on this PC ({item['id']}).")
    if not added["windows"]:
        print("Windows Task Scheduler isn't available here, so it won't fire until the app runs on Windows.")
    return 0


def _print_fabric_differences(found: list[dict]) -> None:
    for d in found:
        print(f"in Fabric: {d['message']} {d['hint']}".rstrip())


def _pipeline_run(args: argparse.Namespace) -> int:
    """A local pipeline run in this process. Its audit lines are the app's for pipeline_run_start
    (server.handle): a "started" line first when the call fails closed (--allow-uncontained), and the
    run refused when that line can't be written; then how the start ended, then pipeline_run_finished.
    The person is this PC's account, marked (cli), as for the agent's own commands."""
    import time

    from . import audit
    from .orchestration import load
    from .orchestration.definition import DefinitionError
    from .orchestration.runner import PipelineRun, RunRefused, real_note

    params = dict(item.partition("=")[::2] for item in args.param)
    call = {"path": args.path, "parameters": params, "mocks": args.mocks,
            "children": dict(item.partition("=")[::2] for item in args.child),
            "max_parallel": args.max_parallel, "wait_scale": args.wait_scale, "timeout_seconds": args.timeout,
            "notebooks": dict(item.partition("=")[::2] for item in args.notebook),
            "allow_uncontained": args.allow_uncontained, "keep_outputs": args.keep_outputs,
            "read_lakehouses": args.read_lakehouse, "workspace_id": args.workspace,
            "sql_projects": dict(item.partition("=")[::2] for item in args.sql_project)}
    svc = Service()
    log = getattr(svc, "audit", None)
    who = f"{getattr(log, 'os_user', '') or 'unknown'} (cli)"
    began = time.monotonic()

    def note(action: str, outcome: str, details: dict, error: str = "", reason: str = "") -> None:
        """A line after the work has started or ended: never stops it, as for the app's own calls."""
        try:
            if log is not None:
                log.record(action, outcome, time.monotonic() - began, details, who=who, error=error, reason=reason)
        except Exception as exc:  # noqa: BLE001 - stderr says the line is missing
            print(f"audit: could not record {action}: {type(exc).__name__}: {exc}", file=sys.stderr)

    if audit.fails_closed("pipeline_run_start", call):
        try:
            if log is None:
                raise RuntimeError("no audit log")
            log.record("pipeline_run_start", "started", 0.0, call, who=who)
        except Exception as exc:  # noqa: BLE001 - any failure to write refuses the run
            print("error: " + audit.NOT_RECORDED.format(error=f"{type(exc).__name__}: {exc}"))
            return 2
    try:
        imp = load(args.path)
        children = {}
        for item in args.child:
            key, _, path = item.partition("=")
            children[key] = load(path)
        mocks = json.loads(Path(args.mocks).read_text(encoding="utf-8")) if args.mocks else None
    except (DefinitionError, OSError, ValueError) as exc:
        note("pipeline_run_start", "error", call, error=str(exc))
        print(f"error: {exc}")
        return 2
    run_id, notebooks, data = str(uuid.uuid4()), None, None
    if args.notebook:
        from .pipeline_notebooks import LocalNotebooks
        notebooks = LocalNotebooks(svc, run_id, call["notebooks"], args.allow_uncontained, args.keep_outputs)
    if args.read_lakehouse or args.sql_project:
        from .pipeline_data import LocalData
        data = LocalData(svc, run_id, notebooks, args.workspace, lakehouse_reads=args.read_lakehouse,
                         sql_projects=call["sql_projects"])
    run = PipelineRun(imp, parameters=params, mocks=mocks, children=children, max_parallel=args.max_parallel,
                      wait_scale=args.wait_scale, timeout_seconds=args.timeout, run_id=run_id, notebooks=notebooks,
                      data=data)
    if not args.json:
        from .orchestration.gotchas import check as fabric_differences
        _print_fabric_differences(fabric_differences(imp))
    started = False
    try:
        problems = run.check()
        if problems:
            raise RunRefused(problems)
        acts = imp.pipeline.all_activities()
        if (notebooks is not None and notebooks.lakehouses(acts)) or (data is not None and data.lakehouses(acts)):
            svc.auth.storage_token()  # sign in before anything runs
        note("pipeline_run_start", "ok", call)
        started = True
        run.run()
    except RunRefused as exc:
        if not started:
            outcome, why = audit.outcome({"ok": False, "problems": exc.problems})
            note("pipeline_run_start", outcome, call, reason=why)
        for p in exc.problems:
            print(f"refused: {p['code']}" + (f" [{p['activity']}]" if p.get("activity") else "") + f": {p['message']}")
        return 2
    except KeyboardInterrupt:
        run.cancel()
        if not started:
            note("pipeline_run_start", "error", call, reason="cancelled")
        if notebooks is not None:
            notebooks.stop()
        print("cancelled")
        return 1
    except Exception as exc:
        if not started:
            note("pipeline_run_start", "error", call, error=f"{type(exc).__name__}: {exc}")
        raise
    finally:
        if notebooks is not None:
            notebooks.finish()
        if started:  # how the run ended, as the app's background run records it
            reason = "cancelled" if run.cancelled and run.state != "failed" else (
                {"succeeded": "", "cancelled": "cancelled"}.get(run.state, "failed"))
            note("pipeline_run_finished", "error" if reason else "ok",
                 {"run_id": run.id, "pipeline": run.pipeline.name, "state": run.state}, reason=reason)
    record = run.to_json()
    if args.json:
        print(json.dumps(record, indent=2, default=str))
    else:
        for a in record["activities"]:
            where = f" ({a['label']})" if a["label"] else ""
            how = " [mock]" if a["executed_by"] == "mock" else ""
            err = f": {a['error']['message']}" if isinstance(a.get("error"), dict) else ""
            print(f"{a['state']:<10} {a['name']}{where}{how}{err}")
        print(f"run {record['run_id']}: {record['state']} in {record['seconds']} s")
        print(real_note(record["real"]))
    return 0 if run.state == "succeeded" else 1


def _audit(args: argparse.Namespace) -> int:
    from pathlib import Path

    from .audit import AuditLog
    from .service import data_dir
    from . import audit_chain
    if args.folder and args.agent_home:
        print("Give --folder or --agent-home, not both", file=sys.stderr)
        return 2
    named = Path(args.agent_home) / "audit" if args.agent_home else Path(args.folder) if args.folder else None
    folder = named or data_dir() / "audit"
    if args.verify_export:
        result = audit_chain.verify_export(Path(args.verify_export), named)
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    if args.export:
        try:
            made = audit_chain.export(folder, Path(args.export), args.since, replace=args.replace)
        except ValueError as exc:
            print(exc, file=sys.stderr)
            return 2
        if folder.resolve() == (data_dir() / "audit").resolve():  # this PC's trail records that a copy was taken (after it)
            try:
                AuditLog(folder).record("audit_export", "ok", 0.0, {"since": args.since, "lines": made["lines"],
                                                                    "sha256": made["sha256"]})
            except Exception as exc:  # noqa: BLE001 - the copy is made; say the line is missing
                print(f"audit: could not record the export: {type(exc).__name__}", file=sys.stderr)
        print(json.dumps(made, indent=2))
        return 0
    log = AuditLog(folder)
    if args.verify:
        result = log.verify()
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    for entry in log.recent(args.limit, args.action):
        print(json.dumps(entry, default=str))
    return 0


def _run_schedule(schedule_id: str, trigger: str) -> None:
    """No console and no one watching: log to a file, never open a sign-in window."""

    from .audit import outcome as audit_outcome
    from .server import _log_file
    if sys.stdout is None or sys.stderr is None or sys.executable.lower().endswith("pythonw.exe"):
        sys.stdout = sys.stderr = _log_file()
    import time
    service = Service(headless=True)
    started = time.monotonic()
    result = service.run_schedule(schedule_id, trigger)
    try:
        outcome, reason = audit_outcome(result)
        service.audit.record("run_schedule", outcome,
                             time.monotonic() - started, {"schedule_id": schedule_id, "trigger": trigger},
                             who=(service._auth.signed_in_user() or "") if service._auth else "",
                             error=str(result.get("error") or result.get("message") or "") if result.get("status") == "failed" else "",
                             reason=reason)
    except Exception as exc:  # noqa: BLE001 - the run's own result matters more than its audit line
        print(f"audit: {type(exc).__name__}: {exc}")
    print(json.dumps(result, default=str))
    raise SystemExit(0 if result["status"] != "failed" else 1)


def _nb_run(args: argparse.Namespace) -> int:
    """nb run: the notebook in a child process (nb_run), its report printed, exit 0, 1 or 2."""
    from . import jsonfile, nb_run

    if not 0 < args.timeout < float("inf"):
        print("--timeout: a number of seconds, more than 0")
        return 2
    try:
        params = nb_run.parse_params(args.param)
    except nb_run.RunError as exc:
        print(exc)
        return 2
    rep = nb_run.run(args.path, params, keep_outputs=args.keep_outputs or "", seconds=args.timeout)
    print(json.dumps(rep, indent=2, default=str) if args.json else "\n".join(nb_run.text(rep)))
    if args.report:
        try:
            jsonfile.write_text(Path(args.report), json.dumps(rep, indent=2, default=str) + "\n", newline="\n")
        except OSError as exc:  # the pipeline keeps a report it was promised: without it, the run can't pass
            print(f"--report: couldn't write {args.report} ({exc.strerror or exc}), so the run is refused (exit 2).",
                  file=sys.stderr)
            return 2
    return int(rep["exit_code"])


def _run_notebooks(args: argparse.Namespace) -> None:
    """Home's Run several: the batch's background process, or one notebook of it. No console and no
    one watching, so never a sign-in window; one notebook's result is the last line it prints."""
    from .server import _log_file
    if args.command == "run-notebooks" and (sys.stdout is None or sys.executable.lower().endswith("pythonw.exe")):
        sys.stdout = sys.stderr = _log_file()
    service = Service(headless=True)
    if args.command == "run-notebooks":
        service.run_notebook_batch(args.batch_id)
        return
    row = service.run_batch_notebook(args.batch_id, args.index)
    sys.stdout.write("\n" + json.dumps(row, default=str) + "\n")
    sys.stdout.flush()
    raise SystemExit(0 if row.get("status") != "failed" else 1)


if __name__ == "__main__":
    main()
