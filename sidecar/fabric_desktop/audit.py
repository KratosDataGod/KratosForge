"""The audit trail (FD-125): who did what, where, when, and how it ended.

Every engine call that changes something or runs something (a notebook cell, a SQL query, a run,
a publish, a promote, a write to OneLake, a schedule, a setting) adds one line to
``<data>/audit/audit-YYYY-MM.jsonl``. Read-only calls (listing, previewing, polling) don't.

Each line holds:

    at, action, outcome (ok or error; "started" before a call in FAIL_CLOSED), seconds, and reason (one of REASONS) when a call that
             returned rather than raised refused or partly failed
    who (the signed-in account), tenant, host, os user, app version, compute ("this PC")
    target   the call's short identifying values: workspace, lakehouse, environment, entity,
             notebook name, ids. Code, SQL, cell text and data are never recorded.
    error    the error, with secrets removed
    prev, hash   a SHA-256 chain (audit_chain.py): each line's hash covers the line before it, so a
                 deleted or edited line shows up in ``fabric-desktop audit --verify``. The app, scheduled
                 runs and the agent append under one lock, so they never fork the chain

It is append-only and local to the PC (or to the agent's home on a server). It is evidence for the
person and their organization, not a security boundary: someone who controls the PC can delete
the whole folder, which ``--verify`` can't detect. Ship the files to a log store when that
matters.
"""

from __future__ import annotations

import getpass
import json
import socket
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from . import __version__, audit_chain
from .redact import secrets

UNREADABLE = "unreadable_line"  # the action of the placeholder row recent() shows for a damaged line
SCHEMA = "audit@1"
GENESIS = audit_chain.GENESIS

# Calls that only read or watch. Everything else is recorded, so a new call is audited unless it
# is added here on purpose. academy_run and learn_lab_run run a learner's code, but in a sandbox
# whose writes are rolled back, so they change nothing a person would audit; pbi_embed_token is
# left off because it issues a credential. optimize_check_all writes nothing to any lakehouse; it
# only refreshes this PC's own registry notes (schema version, access, last check). That local
# bookkeeping is the only write allowed here: never list a call that writes elsewhere.
READ_ONLY = frozenset("""
commercial_status commercial_view_as commercial_compare commercial_matrix commercial_licence_check commercial_licence_order academy_certificates academy_certificate_request academy_certificate_check
skins_list native_commands_list parity_matrix access_platform_grants databricks_catalog databricks_catalog_item databricks_compute databricks_job_validate databricks_jobs_named access_cache access_find_person access_lakehouse access_review access_who_can_read agents_list all_schedules cached_schemas app_settings
editor_pending editor_status telemetry_status support_bundle_preview folder_on_this_pc benchmark_notebooks capacity_health catalog catalog_tables cost_report endorsements environment fabric_runs
governance_applicability governance_overview governance_policy governance_resolve history
governance_templates governance_last_check governance_practice_settings governance_product_checklist
incidents_list incidents_summary kernel_complete kernel_inspect kernel_sessions kernel_variable_detail kernel_variables notebook_frame_page notebook_frame_profile notebook_frame_query_profile notebook_frame_chart notebook_frame_wrangle mesh_about mesh_home mesh_map mesh_members mesh_overview notebook_environments environment_job
mesh_workspace_domains meta_alerts meta_compare meta_drift meta_entity meta_entity_shortcuts meta_fabric_result
meta_data_health meta_data_health_list meta_freshness meta_health meta_last_release meta_releases meta_rollback_preview meta_key_lookup meta_key_notebook meta_keys meta_model_plan
meta_model_ossie_models meta_model_ossie_export meta_model_ossie_read meta_model_ossie_preview
meta_model_directlake_setup meta_model_directlake_check
meta_model_ossie_folders meta_model_ossie_export_folder meta_model_semantic_view_status
meta_model_dictionary meta_model_dictionary_preview
meta_openlineage_preview meta_preflight meta_profile_preview meta_project meta_promote_check meta_promote_impact
meta_quarantine meta_run_detail meta_runs meta_runs_all meta_schedules meta_table_history meta_varlib
meta_versions notebook_dependencies notebook_table_versions notebook_inputs notebook_places notebook_runs notebook_schedules notebook_syntax notebook_symbol notebook_format notebook_practices notebook_practice_rules notebook_plotly_js open_notebook pc_schedule_runs
pc_schedules_for time_zones platform_admins platform_audit platform_change_window platform_domains platform_entra_check platform_entra_find platform_entra_groups platform_entra_script platform_glossary platform_key_tables
platform_access_reviews platform_landing platform_landing_files platform_overview platform_owner_coverage platform_product_items platform_product_trust platform_products platform_requests platform_sources
platform_status platform_whoami poll_cell preview_file preview_notebook preview_table prove_check
prove_list prove_rules_get prove_status queue_list receipt_get receipt_redactions replay_bundle_preview replay_bundles_list replay_check run_as_list shortcut_access
shortcut_center shortcut_changes shortcut_check shortcut_connections shortcut_find_moved shortcut_preflight shortcut_readers
shortcut_request_envs
placement_advice shortcut_rules side_by_side_list side_by_side_status table_columns wizard_preview wizard_templates
workload_capacity_use workload_detail workload_preflight workloads_list workspace_marks item_pins notebook_details notebook_batch xray xray_adopt_plan
xray_optimize_check xray_vacuum_preview xray_staging_preview
sql_analyze sql_practices sql_practice_rules sql_export_status sql_format sql_function_help sql_page sql_column_stats sql_status sql_file_info sql_file_read sql_compare sql_grid_edit_check
sql_templates_list sql_queries_list wh_projects_list wh_project_files wh_project_read wh_project_compare wh_project_diff wh_project_deploy_plan wh_monitoring_status wh_running wh_connection forge_blocks_catalog forge_block_describe forge_block_generate forge_library_list forge_library_get forge_lesson_info
fabric_item_support deploy_preview fabric_git_links fabric_git_check fabric_git_overview fabric_git_status git_branches git_capacity_diff git_commit_detail git_locations git_compare git_diff git_file_at git_info git_log git_notebook_info git_op_status git_platform_diff git_settings git_status git_vscode_plan side_by_side_writes side_by_side_cores
local_delta_history local_explain local_query_status local_transform_plan local_transform_runs
pipeline_compatibility pipeline_export pipeline_import
usage_preview companion_status
risk_check meta_risk_gate risk_settings meta_optimize_check
model_bpa_status model_bpa_risk model_bpa_share_preview model_semantic_share_preview
incidents_board incidents_for_me incident_sla_policy incidents_history incident_impact
optimize_discover optimize_findings optimize_recommendations optimize_status optimize_check_all optimize_upgrade_plan optimize_dashboard optimization_assess optimization_share_preview excellence_assess
cp_status cp_discover cp_plan cp_adopt_preview cp_check cp_cost cp_inventory cp_upgrade_plan cp_export
tenant_settings_history
platform_notify_settings platform_notify_open
pipeline_run_check pipeline_run_status pipeline_runs pipeline_list
fabric_pipeline_runs fabric_pipeline_activity_runs workspace_pipelines workspace_pipeline_definition fabric_connections workspace_dataflows workspace_dataflow_definition fabric_dataflow_refreshes
workspace_copy_jobs workspace_copy_job_definition fabric_copy_job_runs
notebook_versions notebook_version notebook_version_compare notebook_validate_check notebook_validate_list notebook_validate_status notebook_cleanup_plan notebook_cleanup_apply
notebook_resources
local_writes
notebook_folders
notebook_file_path notebook_disk_stamp notebook_name_for_path notebook_listing notebook_search notebook_import_check notebook_delete_check notebook_deleted notebook_fabric_check notebook_fabric_step_check notebook_vorder_cell notebook_fabric_step_result notebook_publish_check
notebook_formats_import_check notebook_print_page notebook_report_open notebook_report_page notebook_prod_pending
profile_get profile_report profile_avatar profile_mastery
notebook_comments_list
engine_catalog engine_connections engine_prepare engine_state engine_poll_cell engine_profiles engine_discover databricks_runs databricks_run databricks_billing_last databricks_sync_pairs databricks_sync_compare databricks_bundle_targets databricks_bundle_validate databricks_bundle_plan snowflake_check connection_check snowpark_api_check snowflake_objects snowflake_object snowflake_tasks snowflake_dynamic_tables platform_sql_select snowflake_warehouses
databricks_volumes databricks_volume_describe databricks_volume_files
compare_platforms
learn_catalog learn_module learn_lab_run learn_lab_check learn_lab_hint learn_rule_guides learn_dismissals
learn_fixes learn_fix_compare learn_fix_checked learn_patterns learn_team_notes
academy_catalog academy_plan academy_certifications academy_certification academy_exercise academy_run academy_validate academy_hint academy_readiness academy_sandbox_status
pbi_embed_content
appstudio_home appstudio_open appstudio_history appstudio_versions appstudio_preview appstudio_connections appstudio_publish_check
fabricapps_open fabricapps_tools fabricapps_workspaces appstudio_ai_tiles appstudio_ai_azure_deployments fabricapps_app_tools fabricapps_apps fabricapps_change_files
academy_exam_home academy_exam_heartbeat academy_exam_review
""".split())

# Parameters that hold code, queries or data: never recorded, only noted as given.
_CONTENT = frozenset({"code", "source", "sql", "query", "statement", "statements", "params", "text", "cells", "content", "ipynb", "body", "value", "values",
                      "rows", "data", "parts", "definition", "notes", "description", "spec", "toml", "changes", "events", "routes",
                      "report_summary", "identity", "teams_webhook"})
_MAX = 200


def audited(method: str) -> bool:
    return method not in READ_ONLY and not method.startswith("list_")


def target(params: dict[str, Any]) -> dict[str, Any]:
    """The identifying values of a call's parameters; code, queries and data are left out.

    Nested objects are walked with a stack of their own, not by recursion, so parameters nested
    thousands deep (a caller's arguments) still get their line rather than stopping the audit."""
    top: dict[str, Any] = {}
    # Each level: its items still to read, what it keeps, and where that goes in its parent.
    stack: list[tuple[Iterator[tuple[Any, Any]], dict[str, Any], dict[str, Any] | None, Any]] = [
        (iter(params.items()), top, None, None)]
    while stack:
        items, out, parent, parent_key = stack[-1]
        for key, value in items:
            if key.lower() in _CONTENT or any(word in key.lower() for word in ("secret", "password", "token")):
                out[key] = "(given)"
            elif isinstance(value, (bool, int, float)) or value is None:
                out[key] = value
            elif isinstance(value, str):
                out[key] = secrets(value) if len(value) <= _MAX else "(given)"
            elif isinstance(value, list) and len(value) <= 20 and all(isinstance(v, str) and len(v) <= _MAX for v in value):
                out[key] = [secrets(v) for v in value]
            elif isinstance(value, dict):
                stack.append((iter(value.items()), {}, out, key))
                break
            else:
                out[key] = "(given)"
        else:
            stack.pop()
            if parent is not None:
                parent[parent_key] = out if len(json.dumps(out, default=str)) <= 4 * _MAX else "(given)"
    return top


# Calls that must not run without a record: a "started" line is written before them, and they are
# refused when it can't be (a full disk, a locked file). These Prod-reaching changes, deletes in Fabric
# and removals of someone's access always; any other call when it is aimed at Prod (an env or target of
# "prod"); and any other call when it is given a confirmation, an approval, a typed name, a risk-check
# acknowledgement, an override or a go-ahead to replace what is there (a non-empty value). An ordinary
# query or edit still runs as before when its line can't be written.
FAIL_CLOSED = frozenset({"meta_promote", "meta_rollback", "meta_restore", "xray_optimize", "xray_vacuum", "shortcut_repoint",
                         "shortcut_repoint_many", "shortcut_undo", "shortcut_accept_risk",
                         # a delete in Fabric or OneLake: a shortcut, a OneLake security role, a job schedule
                         # (a pipeline's, a notebook's, the metadata project's runner), a leftover staging
                         # lakehouse, a proof's or replay's outputs
                         "delete_shortcut", "access_delete_role", "delete_fabric_schedule", "delete_notebook_schedule",
                         "meta_delete_schedule", "xray_remove_staging", "prove_delete_outputs", "replay_delete_outputs",
                         # a delete in the shared platform catalog, and a governance policy taken off a scope
                         "platform_delete_domain", "platform_delete_landing_zone", "platform_delete_source",
                         "platform_remove_product_item", "governance_template_delete", "governance_unassign",
                         # someone's access taken away: a data product grant, a platform admin, an AI tool.
                         # (academy_sandbox_remove_grants isn't: it takes the exercise sandbox's read
                         # permission off this PC's Python, which only narrows access, and the next exercise
                         # grants it again.)
                         "platform_revoke", "platform_remove_admin", "integrations_revoke_client",
                         # a paired phone removed (Settings > Mobile companion, a developer preview)
                         "companion_remove",
                         # someone's warehouse session stopped (KILL), which rolls back its open work (PB-150)
                         "wh_running_stop",
                         # an access review's confirmation that projects still need a product's data: it
                         # keeps their access, and takes no go-ahead parameter to be read (WR-410)
                         "platform_confirm_access"})
# Parameter names, matched exactly. test_audit lists every audited method's parameters that look like
# one of these and fails on a name in neither set, so a new one is reviewed rather than missed.
GUARD_PARAMS = frozenset({
    "confirm", "confirmed", "confirm_name", "confirm_deletes", "confirm_unknown", "confirm_writes",
    "approve", "approval_id", "typed", "risk_id", "risk_ids", "require_acknowledgement",
    "allow", "allow_commands", "allow_override", "allow_secrets", "allow_uncontained", "force",
    # a go-ahead to replace what is already there: a Fabric item changed since it was published from
    # here, a report or model of that name, files of a warehouse project, a file picked on Save as,
    # a saved engine connection (named by its id)
    "replace", "replace_fabric_changes", "overwrite",
    # a schedule allowed to be started from a paired phone (companion_allow): it widens what a phone may do
    "allowed"})
NOT_GUARD_PARAMS = frozenset({"expect"})        # the version a tab opened, not a go-ahead
_PROD_PARAMS = ("env", "envs", "target")


def _given(value: Any) -> bool:
    return value not in (None, False, "", 0, [], {})


def _is_prod(value: Any) -> bool:
    """Whether ``value`` names prod, anywhere in its lists, or in an object's own env, envs or target. A
    stack rather than recursion, so a value nested thousands deep is read too."""
    stack = [value]
    while stack:
        value = stack.pop()
        if isinstance(value, (list, tuple, set, frozenset)):
            stack.extend(value)
        elif isinstance(value, dict):  # a target given as an object, such as a PC schedule's {"kind": "meta", "env": ...}
            stack.extend(value.get(key) for key in _PROD_PARAMS)
        elif isinstance(value, str) and value.strip().lower() == "prod":
            return True
    return False


def fails_closed(method: str, params: Any) -> bool:
    """Whether this call of ``method`` with ``params`` runs only once its line is written."""
    if method in FAIL_CLOSED:
        return True
    if not isinstance(params, dict):
        return False
    return any((key in GUARD_PARAMS and _given(value)) or (key in _PROD_PARAMS and _is_prod(value))
               for key, value in params.items())


NOT_RECORDED = ("The audit log couldn't be written, so this didn't run ({error}). Free some disk space for "
                "KratosForge's data folder, or close what holds its audit file, then try again.")


# Why a call that returned (rather than raised) still counts as an error: one of these fixed codes,
# never anything taken from the reply's text.
REASONS = ("refused", "busy", "policy", "preview", "invalid", "partial", "failed", "cancelled")
_DONE = ("ok", "skipped")


def outcome(result: Any) -> tuple[str, str]:
    """("ok", "") or ("error", reason) for a call's result.

    A call that refuses or partly fails without raising says so in what it returns: ``ok`` False
    (busy, a policy, only a preview, a definition with problems), a non-empty ``failed`` list, a
    ``status`` of failed, or run rows (meta runs) where a row didn't end ok or skipped. The app, PC
    schedules and the agent all use this, so one run reads the same whichever way it started."""
    if isinstance(result, list):
        rows = [r for r in result if isinstance(r, dict) and "status" in r and "entity" in r]
        bad = [r for r in rows if r.get("status") not in _DONE]
        if bad:
            return "error", "partial" if len(bad) < len(rows) else "failed"
        return "ok", ""
    if not isinstance(result, dict):
        return "ok", ""
    if result.get("ok") is False:
        if result.get("preview"):
            return "error", "preview"
        codes = [str(p.get("code") or "") for p in result.get("problems") or [] if isinstance(p, dict)]
        if "busy" in codes:
            return "error", "busy"
        if any("policy" in c or "uncontained" in c or "not_allowed" in c for c in codes):
            return "error", "policy"
        return "error", "invalid" if codes else "refused"
    if result.get("status") == "failed":
        return "error", "failed"
    failed = result.get("failed")
    if isinstance(failed, list) and failed:
        done = result.get("done")
        return "error", "partial" if isinstance(done, list) and done else "failed"
    return "ok", ""


class AuditLog:
    def __init__(self, folder: Path, app: str = "desktop"):
        self.folder = Path(folder)
        self.app = app
        self.host = socket.gethostname()
        try:
            self.os_user = getpass.getuser()
        except Exception:  # noqa: BLE001 - no user name on this system
            self.os_user = ""

    def _files(self) -> list[Path]:
        return audit_chain.files(self.folder)

    def record(self, action: str, outcome: str, seconds: float, params: dict[str, Any] | None = None,
               who: str = "", tenant: str = "", compute: str = "this PC", error: str = "",
               reason: str = "") -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        entry: dict[str, Any] = {
            "schema": SCHEMA, "at": now.isoformat(timespec="milliseconds"), "action": action, "outcome": outcome,
            "seconds": round(seconds, 3), "who": who, "tenant": tenant, "host": self.host, "os_user": self.os_user,
            "app": self.app, "version": __version__, "compute": compute, "target": target(params or {}),
        }
        if error:
            entry["error"] = secrets(error)[:1000]
        if reason:
            if reason not in REASONS:
                raise ValueError(f"reason is one of {', '.join(REASONS)}")
            entry["reason"] = reason
        audit_chain.append(self.folder, entry)  # under the folder's lock: no other process forks the chain
        return entry

    def entries(self, unreadable: bool = False) -> Iterator[dict[str, Any]]:
        """Every line, oldest first. A line that isn't a JSON object is left out (``verify()`` names it), or
        with ``unreadable`` given as a placeholder row (UNREADABLE) that says which line, so a list of the
        trail shows where it is damaged rather than skipping over it."""
        for path in self._files():
            for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):  # a stray byte: that line only
                if not line.strip():
                    continue
                try:
                    entry = json.loads(line)
                except (ValueError, RecursionError):  # reported by verify(); RecursionError: nested too deep
                    entry = None
                if isinstance(entry, dict):
                    yield entry
                elif unreadable:
                    yield {"schema": SCHEMA, "at": "", "action": UNREADABLE, "outcome": "error", "seconds": 0,
                           "who": "", "params": {}, "file": path.name, "line": number,
                           "error": (f"{path.name} line {number} isn't an audit line, so it can't be shown. "
                                     "Run --verify to see what the trail check finds.")}

    def recent(self, limit: int = 200, action: str = "") -> list[dict[str, Any]]:
        """The newest lines, newest first. A line that can't be read shows as a placeholder row
        (UNREADABLE) in the full list; a list of one action leaves it out."""
        rows = [e for e in self.entries(unreadable=not action) if not action or e.get("action") == action]
        return rows[-limit:][::-1]

    def verify(self) -> dict[str, Any]:
        """Walks the chain: every line's hash must match its content and the line before it."""
        return audit_chain.verify(self.folder)
