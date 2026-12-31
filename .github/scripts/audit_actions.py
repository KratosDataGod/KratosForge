"""Write docs/audit-actions.md: every action this PC's audit trail can name, and what its line records.

Run from sidecar/:  python ../.github/scripts/audit_actions.py > ../docs/audit-actions.md

Two kinds of action reach the trail (``audit-YYYY-MM.jsonl``):

- the actions the engine, the command line and the headless agent write by name (ACTIONS below,
  each described by hand), and
- every engine call the app window makes that isn't a read (``audit.audited``): the line is named
  after the call, and its ``target`` holds the call's parameters, with code, queries and data
  shown as ``(given)``.

sidecar/tests/test_audit_actions_doc.py fails when an action is written without its line on the
page, so a new action is described here before it ships.
"""

from __future__ import annotations

import inspect
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from fabric_desktop import audit, server  # noqa: E402
from fabric_desktop.service import Service  # noqa: E402

# Actions written by name, not as an engine call: what each line is for and what its target holds.
ACTIONS = {
    "agent_enqueue": ("agent", ("A metadata run queued on the headless agent from its command line, or refused "
                      "because the queue is full (`refused`)."), "env, entities, backfill, cascade, agent"),
    "agent_requeue": ("agent", ("A dead or failed agent job put back in the queue from the command line. `who` is "
                      "the Windows account."), "job_id, agent"),
    "agent_prune": ("agent", ("Finished jobs older than the retention removed from the agent's queue (not on a "
                    "dry run)."), "jobs (how many), days, agent"),
    "agent_job": ("agent", ("One run of a queued job by the agent: `started` first when it is aimed at Prod, "
                  "then `ok`, `error` (with the tables that failed) or `lease_lost`."),
                  "job_id, env, entities, project, agent, and the run's table counts"),
    "audit_export": ("audit", ("A copy of this PC's trail taken with `audit --export` (written after the copy, "
                     "so it isn't in it)."), "since, lines, sha256"),
    "audit_pruned": ("audit", ("Month files older than the audit retention deleted. Written before they go, "
                     "and nothing is deleted when it can't be."), "trail, days, files, through (the last month)"),
    "receipts_pruned": ("audit", "Old write receipts deleted under the same retention.", "days, receipts"),
    "backup_restore": ("backup", ("A backup restored from the command line: `started` first (refused when it "
                       "can't be written), then how it ended."), "backup (the zip's path), agent_home, counts"),
    "editor_pair_request": ("VS Code", "A VS Code window asked to pair with the app.", "window"),
    "editor_unpair": ("VS Code", "A paired VS Code window let go of.", "window"),
    "editor_run": ("VS Code", "A notebook cell run from a paired VS Code window.", "notebook, window"),
    "editor_interrupt": ("VS Code", "A run stopped from a paired VS Code window.", "notebook, window"),
    "editor_write_approved": ("VS Code", "A write from VS Code that you allowed.", "notebook, target"),
    "editor_write_denied": ("VS Code", "A write from VS Code that you refused.", "notebook, target"),
    "fabric_run_finished": ("Fabric", ("How a Fabric job this app started ended, once it ends: `ok`, or `error` with "
                            "`failed`, `cancelled` or `refused`."), "job_id, kind, name, workspace_id, item_id, status"),
    "lineage_send": ("metadata", ("A metadata run's lineage sent to the team's catalog: `ok`, or `error` with "
                     "`partial` or `failed`."), "env, catalog_host, tables, sent, not_sent, reasons"),
    "notebook_maintenance": ("notebooks", ("OPTIMIZE, VACUUM or RESTORE run from notebook code: `started` first, or "
                             "`error` with `refused`. The cell's own line shows its code only as `(given)`."),
                             "operation, workspace_id, table"),
    "notice_not_delivered": ("workloads", ("A Teams or email notice that couldn't be sent, or messages dropped "
                             "from its outbox. Addresses are taken out of the error."),
                             "outbox, queued, dropped, unconfirmed, waiting, lost"),
    "pipeline_run_start": ("pipelines", ("A pipeline run on this PC started from the command line: `started` "
                           "first when it must not run unrecorded."), ("path, mocks, children, notebooks, "
                           "workspace_id, and the run's limits")),
    "pipeline_run_finished": ("pipelines", ("How a pipeline run on this PC ended: `ok`, or `error` with `failed` "
                              "or `cancelled`."), "run_id, pipeline, state"),
    "policy_file_seen": ("policy", "The first time the app reads IT's policy file or Group Policy on this PC.",
                         "sha256, state, managed, file, registry_sha256, ignored"),
    "policy_file_changed": ("policy", ("IT's policy file or Group Policy changed since the last look (the hash "
                            "before and after)."), ("sha256, previous, state, managed, file, registry_sha256, "
                            "registry_previous, ignored")),
    "keep_in_fabric_refused": ("policy", ("A read of a workspace's data on this PC that IT's Keep in Fabric policy "
                               "refused (`refused`), at most once a minute for the same workspace and action. "
                               "No data is recorded."), "workspace_id, purpose, unreadable"),
    "run_schedule": ("schedules", ("A schedule on this PC ran (by Windows Task Scheduler or Run now): `started` "
                     "first when aimed at Prod, then how it ended."), "schedule_id, trigger"),
    "sql_execution": ("SQL", ("How a SQL query run ended: `ok` when it completed, otherwise `error`. The query "
                      "itself is never recorded."), ("execution, state, dialect, permission, rows, target, "
                      "workspace_id, lakehouse_id, lakehouse, project")),
}

HEAD = """# Audit actions

Every line in this PC's audit trail names an **action**. This page lists each one and what its line
records, so IT can write queries and alerts against the trail and send it to their own log store.
How the trail is kept, read and checked is in the [user guide](user-guide.md#audit-trail).

This page is generated by `.github/scripts/audit_actions.py`, and a test fails when an action is
written without its line here.

## What every line holds

| Field | What it holds |
| --- | --- |
| `schema` | `audit@1` |
| `at`, `seconds` | When it started (UTC) and how long it took |
| `action` | One of the names on this page |
| `outcome` | `ok`, `error` or `started` (a line written before work that must not run unrecorded) |
| `reason` | Only when it ended without doing what was asked: `refused`, `busy`, `policy`, `preview`, `invalid`, `partial`, `failed` or `cancelled` |
| `error` | The error text, with tokens, keys and passwords taken out |
| `who`, `tenant` | The account signed in to the app, and its tenant (the Windows account for command-line actions) |
| `host`, `os_user`, `app`, `version`, `compute` | The PC, its Windows account, `desktop` or `agent`, the engine version, and where it ran |
| `target` | What it was done to (the columns below). Code, SQL, cell contents and data show as `(given)` |
| `prev`, `hash` | The SHA-256 chain linking each line to the one before |

## Send the trail to your own log store

The trail is plain JSON lines, one file a month, so the collector your team already runs can read it.
Nothing new needs to be installed or hosted for KratosForge.

| Where | Folder |
| --- | --- |
| The app | `%LOCALAPPDATA%\\FabricDesktop\\audit\\` |
| The headless agent | `audit\\` in the agent's home folder |

Point your collector at `audit-*.jsonl` in that folder and read it as JSON:

- **Azure Monitor Agent**: add a data collection rule with a *Custom JSON Logs* data source, file pattern
  `%LOCALAPPDATA%\\FabricDesktop\\audit\\audit-*.jsonl`, and a custom table whose columns are the fields
  above (`target` as dynamic).
- **Splunk Universal Forwarder**: a `[monitor://...\\audit\\audit-*.jsonl]` stanza with `sourcetype = _json`.
- **Fluent Bit**: a `tail` input on the same pattern with a `json` parser, to any output you use.

Read only files named `audit-YYYY-MM.jsonl`, since a copy or a renamed file isn't part of the trail. Don't
collect `head.json` or `.lock`. Lines are only ever added at the end and never changed, so a collector
that remembers where it stopped won't send any line twice. A line cut short by a power cut stays as it
is and the next line starts on its own, so have the collector skip a line that isn't JSON.

To check later that what arrived matches what was written, keep `prev` and `hash` and compare a store's
lines with `fabric-desktop audit --export` and `--verify-export`.

Lines worth an alert: `outcome` `error` on a `started` action (work that began and failed), any
`policy_file_changed`, `editor_write_denied`, `notice_not_delivered`, and `audit_pruned` sooner than
your retention.

Not on this page: calls from AI tools through the local API or MCP server are kept in their own
activity list (**Settings > Integrations > Recent activity**), and actions on a shared platform go to
**Platform > Audit**.
"""

STARTED = {"always": "Always", "go": "When aimed at Prod or given a go-ahead", "prod": "When aimed at Prod",
           "": ""}


def _area(method: str) -> str:
    mod = inspect.getmodule(inspect.unwrap(getattr(Service, method))).__name__.removeprefix("fabric_desktop.")
    mod = mod.removesuffix("_service").replace("central.", "platform ")
    return "app" if mod == "service" else mod


def _params(method: str) -> list[str]:
    return [p for p in inspect.signature(getattr(Service, method)).parameters if p != "self"]


def _started(method: str, params: list[str]) -> str:
    if method in audit.FAIL_CLOSED:
        return "always"
    if set(params) & audit.GUARD_PARAMS:
        return "go"
    return "prod" if set(params) & set(audit._PROD_PARAMS) else ""


def _shown(params: list[str]) -> str:
    out = []
    for p in params:
        hidden = p.lower() in audit._CONTENT or any(w in p.lower() for w in ("secret", "password", "token"))
        out.append(f"{p} (given)" if hidden else p)
    return ", ".join(out) or "nothing"


def engine_actions() -> list[str]:
    return sorted(m for m in server.METHODS if audit.audited(m))


def main() -> None:
    print(HEAD)
    print("## Actions written by name\n")
    print("Written by the engine, the command line and the headless agent, not as an engine call.\n")
    print("| Action | Area | What it records | `target` holds |")
    print("| --- | --- | --- | --- |")
    for name in sorted(ACTIONS):
        area, what, holds = ACTIONS[name]
        print(f"| `{name}` | {area} | {what} | {holds} |")
    print("\n## Engine calls\n")
    print("Each call the app window makes that isn't only a read writes one line named after the call, with how")
    print("it ended. `target` holds the call's parameters, walked into nested values. A parameter marked *(given)*")
    print("never shows its value. **Started line** says when a `started` line comes first, so the call is")
    print("refused when that line can't be written. Calls whose names start with `list_` are reads and")
    print("aren't recorded.\n")
    print("| Action | Area | `target` holds | Started line |")
    print("| --- | --- | --- | --- |")
    for name in engine_actions():
        params = _params(name)
        print(f"| `{name}` | {_area(name)} | {_shown(params)} | {STARTED[_started(name, params)]} |")


if __name__ == "__main__":
    main()
