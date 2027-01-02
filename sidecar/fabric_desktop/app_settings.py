"""App settings: what this person chose, what their organization set, and what the build ships with.

Three places, strongest first:

    policy    %ProgramData%\\FabricDesktop\\policy.json, pushed by IT (Intune, Group Policy files).
              Anything set here wins and shows as "Set by your organization's policy".
    user      %LOCALAPPDATA%\\FabricDesktop\\app-settings.json, written by the Settings page (the
              sidecar's settings.json, beside it, holds other things).
    built in  engine.json next to the engine's python.exe (written by CI), or
              FABRIC_DESKTOP_BUILTIN_CLIENT_ID for builds that run a Python of their own.

With none of them, the app signs in through Microsoft's own Fabric sign-in app
(auth.MICROSOFT_CLIENT_ID), so nobody has to register an app.

The FABRIC_DESKTOP_CLIENT_ID environment variable still works, between policy and user, so
installs set up with setx keep signing in as before.

Keys:
    client_id        the Microsoft Entra app (client) ID the app signs in with; only for an
                     organization that wants its own app registration
    channel          "stable" (default) or "preview": which release the app updates to
    show_preview     false turns off the features that were in Preview until 2026-12-28 (default true).
                     Nothing is in Preview since WR-1375: Settings no longer offers it, and the app puts a
                     person's own false back to true, so in practice only the organization's policy sets it
    forge_animations  the first motion switch, kept so older settings and policy files still work:
                     false means motion_level 0 unless motion_level itself is set
    motion_level     experience mode (docs/forge-animations.md): 0 Professional, 1 Subtle (functional
                     transitions and the achievement reveal; default), 2 Heroic, 3 Legendary
    motion_wolf, motion_sparks, motion_ambient  true (default) to show that family of effects at
                     levels 2 and 3; motion_achievements the same at levels 1 to 3
    motion_follow_system  true (default): Windows' reduced-motion setting turns decorative motion
                     off whatever the level; false lets the chosen level apply anyway
    ui_explanations  "on_request" (default): each page's How this works panel and its one-line
                     explanation open from the title bar's info button; "beside": they show on the
                     page (Settings > Appearance > Layout)
    ui_preview_marks  "tags" (default) or "dots": how Preview features were marked. Nothing is in
                     Preview since WR-1375, so Settings no longer shows it and it changes nothing
    ui_density       "comfortable" (default) or "compact": spacing in tables, lists and toolbars
    ui_skin          the platform skin's id (skins.py): "kratosforge" (default) or another built-in or
                     saved skin. A skin is appearance and page arrangement only
    ui_color_mode    "skin" (default), "light" or "dark": the app's color mode (skins.js colorMode); a policy value
                     applies even with Preview features hidden
    editor_word_wrap  "off" (default), "notebooks", "sql" or "both": which code editors wrap long lines
    editor_font_size  the code font in notebook cells and SQL editors, 10 to 24 px; 0 (default) keeps each
                     editor's own size
    editor_keys      "default" or "vim" (Preview): Vim's modal editing in cells and SQL editors
    editor_key_overrides  a map of editor command to its key, for the commands Settings > Editor lists
    learn_mode       how much learning guidance shows beside your work (docs/learn.md): "expert"
                     findings, About and Dismiss; "professional" (default) adds a line on why and
                     Explain and Show example on request; "guided" opens Explain, adds the lesson
                     that covers a finding and suggests the next lesson on Learn's Home. The first
                     names, "focus" and "learning", still read as "expert" and "guided"
    learn_mode_sql, learn_mode_notebooks  the level for SQL findings or notebook findings only:
                     "same" (default) follows learn_mode; "expert", "professional" or "guided"
                     overrides it for that subject. Checks and policies are the same at every level
    kernel_process   true to run each notebook's cells in a Python process of its own, so Stop
                     and crashes end only that process (default true; false runs cells inside the engine)
    cell_time_limit_minutes  with kernel_process: minutes a cell may run before it's interrupted;
                     0 (default) for no limit
    kernel_memory_limit_gb   with kernel_process: gigabytes the notebook's process may use before
                     it's ended; 0 (default) for no limit. A new process already uses about
                     0.8 GB on Windows (pyarrow), so under 2 leaves a notebook little room
    kernel_max_sessions      with kernel_process: how many notebooks keep a process of their own;
                     opening one more stops the least recently used idle one (default 5)
    kernel_idle_minutes      with kernel_process: stop a notebook's process after this many idle
                     minutes; 0 (default) keeps it
    support_url      where "Report a problem" goes: an https link or a mailto: address
    platform         IT only: the organization's Platform workspaces, {"prod": {"workspace_id": ...}, ...},
                     so every PC joins the same platform without anyone picking it
    auto_update      IT only: false stops the app updating itself; IT then rolls out new builds
                     (default true)
    allow_fabric_runs  IT only: false stops the app starting jobs on Fabric capacity (Run in Fabric,
                     Fabric schedules, table maintenance, the Fabric side of proofs); work stays on
                     the PC (default true)
    allow_tenant_admin_writes  IT only: false stops the app making changes for the whole organization with
                     Fabric's admin API, such as creating a domain in Fabric from Data mesh; reads still
                     work (default true)
    allowed_run_workspaces  IT only: the workspace ids the app may start jobs and Spark sessions in; any
                     other is refused before anything is sent (default: any)
    allowed_capacities  IT only: the capacity ids those jobs may run on, checked against the workspace's
                     capacity before a run starts (default: any)
    allow_staging_cleanup  IT only: false stops the Estate X-ray deleting leftover Dataflow Gen2
                     staging lakehouses; it still lists them (default true)
    allow_notebook_packages  IT only: false stops people installing packages into notebook
                     environments (environments.py); the engine's own packages still work
    notebook_package_folder  IT only: a folder of approved .whl files (a full path on this PC or a
                     network share); notebook environments install from it first (environments.py)
    allow_pypi_packages  IT only: false stops notebook environments reaching PyPI (or the index the
                     PC's pip uses) for a package the folder doesn't have (default true)
    allow_signed_out_schedules  IT only: false stops people setting schedules on this PC to run while
                     they're signed out of Windows (Windows keeps their password with the task); schedules
                     already set that way say so and can only be turned back to signed-in (default true)
    allow_optimize_lakehouse  IT only: false stops Optimize creating, connecting to or writing to a
                     shared optimization lakehouse (default true)
    allow_central_environment  IT only: false stops the app creating, adopting, connecting to or
                     checking a KratosForge Environment (controlplane_service.py) (default true)
    allow_replay_samples  IT only: false removes "A sample of the input data" from replay bundles
                     (replay.py), so a bundle never holds lakehouse data (default true)
    allow_lineage_send  IT only: false stops the app and the agent sending run lineage to a catalog address
                     a project sets (meta/lineage_push.py); the export to a file still works (default true)
    lineage_hosts    the catalog host names this PC sends run lineage to; the person adds one when they
                     choose Allow on a run's "Lineage not sent" result (default: none)
    allowed_tenants  IT only: Microsoft Entra tenant ids people may sign in to; any other account is
                     signed out again (default: any)
    keep_in_fabric_workspaces  IT only (Preview): workspace ids whose data KratosForge never reads onto
                     this PC, or ["*"] for every workspace (keep_in_fabric.py); work there runs in Fabric.
                     A guardrail, not a boundary: Fabric's own access decides who can read the data.
                     A list that can't be read, or holds anything but workspace ids and "*", keeps every
                     workspace in Fabric (default: none)
    allowed_tenants_fail_closed  IT only: true refuses sign-in while the tenant list can't be read (the policy
                     file, the Group Policy key or its allowed_tenants subkey can't be read just now), instead of
                     letting any account sign in (default false: people can still sign in, Chris 2026-10-18)
    sign_in_tenant   the organization sign-in goes to, as a tenant id or a domain like northwind.com:
                     a guest (B2B) account working in the company that invited it. Empty (default):
                     the account's own organization. Set by policy, it is fixed and Settings says IT
                     chose it; it widens where sign-in goes, so only a policy source only administrators
                     could have written sets it (LOOSENING)
    audit_retention_days  IT only: days the audit trails on this PC (the app's, external AI tools' and
                     an agent's) are kept; whole months older than this are deleted, each cleanup
                     recorded first. 0 (default) keeps them; otherwise at least 30
    receipt_retention_days  IT only: days run receipts are kept; 0 (default) keeps them; otherwise
                     at least 30
    local_retention_days  IT only: local copies of lakehouse data (file previews, staged writes, the
                     metadata framework's download cache, replay bundle copies) are deleted after this
                     many days unused;
                     0 keeps them (default 30)
    onelake_writes   "local_first" (default): a notebook cell's table writes are staged on this PC and
                     upload in the background while the cell goes on; the cell ends when they're in.
                     "direct": each write goes to OneLake before the next line runs
    onelake_compression  "zstd" (default) or "snappy": the Parquet codec for tables written to
                     OneLake from this PC. zstd files are about a quarter smaller, so they upload faster
    onelake_skip_unchanged  true (default): an overwrite whose rows match what this app last wrote to
                     the table uploads nothing and makes no new version
    sql_page_rows    the SQL page: rows on each page of a result (default 1000, 100 to 10000)
    sql_time_limit_minutes  the SQL page: minutes a query may run before it's stopped (default 10,
                     0 for no limit, at most 1440)
    sql_memory_limit_percent  the SQL page: share of this PC's memory one query may use (default 60,
                     10 to 90); a larger result spills to the temp folder
    sql_max_concurrent  the SQL page: queries that run at once; more wait in a queue (default 2, 1 to 8)
    sql_temp_dir     the SQL page: folder for spilled data and result snapshots (default: the
                     app data folder's sql-runs)
    sql_result_retention_hours  the SQL page: hours a finished query's result is kept for paging and
                     export (default 24, 0 keeps it only until the app closes, at most 168)
    sql_warehouse_writes  the Warehouse page: false refuses every change to a warehouse (DDL, DML,
                     EXEC), so the page only reads; IT can fix it either way (default true; each
                     change still needs its own confirm)
    wh_monitoring_views  the Warehouse page's Monitoring tab: false stops the app creating monitoring
                     views (KQL querysets) in Fabric; reading monitoring still works (default true)
    sql_platform_remember  the SQL page on a Databricks or Snowflake warehouse: false takes away
                     "Don't ask again", so every run there asks first (default true; policy only)
    find_platforms   Find (Ctrl+K): false stops it listing Databricks, Snowflake and OneLake tables and
                     items from the lists this PC read; pages, notebooks and commands are still found
                     (default true; a Preview feature)
    wh_monitoring_auto  the workspaces whose warehouses get monitoring views without asking again,
                     by workspace id; the person adds one when they tick it on the build confirm
    wh_open_in       what opening a warehouse or SQL analytics endpoint by its name does: "kratosforge"
                     opens the Warehouse page, "fabric" Fabric's own editor in the Fabric portal tab
                     (default kratosforge; Open in Fabric stays on every row)
    fabric_full_screen  the Fabric portal tab fills the window, with a slim bar to leave full
                     screen (default false; the tab's Full screen button sets it)
    telemetry        true to send daily usage counts (telemetry.py); off unless the person turns it on,
                     and IT can fix it either way (default false)
    telemetry_connection_string  IT only: an Application Insights connection string, so usage data
                     goes to the organization's own Azure Monitor instead of KratosBI's
    incident_sla     IT only: minutes to acknowledge and resolve an incident, per priority:
                     {"P1": {"acknowledge_minutes": 15, "resolve_minutes": 240}, ...}; 0 for no target
                     (default: workloads/sla.py DEFAULT_TARGETS)

    fabric_view_sign_in_hosts  IT only, read by the shell: exact host names of the organization's
                     own identity provider (AD FS, Okta, Ping), which the Fabric view may open during
                     sign-in, e.g. ["adfs.contoso.com"] (default: none)
    register_link_scheme  IT only, read by the shell: false stops the app registering kratosforge://
                     links for the Windows user, and removes a registration it made (default true)

The same file also holds the integrations_* and receipt_redactions keys; integrations/policy.py
reads them through read_policy() here, so both read the file by the same rules. The appstudio_* keys
(appstudio_models, appstudio_providers, appstudio_hosts, appstudio_sample_rows) are read the same way
by appstudio/policy.py.

Restrictions fail closed. A policy file that exists but can't be read is replaced by the last copy
that could be read (policy-last-good.json next to the user's settings), as Group Policy keeps its
last applied settings; with no copy, and for a restriction with the wrong kind of value, that
restriction takes its most restrictive value (RESTRICTED here, and integrations/policy.py's for its
keys) rather than the default, except that an unreadable file with no copy doesn't stop sign-in. A missing file means no policy, and deletes the copy.
Other keys of the wrong kind are skipped, so the next place (environment, user, default) applies.
policy_problems() says what in the policy file was ignored or restricted and why, so a typo doesn't
fail silently.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from . import jsonfile
from .redact import one_line
from .auth import MICROSOFT_CLIENT_ID

_log = logging.getLogger(__name__)
# Saved policy copies whose policy file was removed but which couldn't be deleted yet (held past the wait):
# until a delete or a readable policy replaces them, a broken policy file doesn't fall back on them.
_REMOVED_COPY_KEPT: set[Path] = set()

CHANNELS = ("stable", "preview")
DEFAULTS: dict[str, Any] = {"client_id": MICROSOFT_CLIENT_ID, "channel": "stable", "show_preview": True, "support_url": "",
                            "platform": {}, "kernel_process": True, "auto_update": True, "allow_fabric_runs": True,
                            "allow_replay_samples": True, "allowed_tenants": [], "allowed_tenants_fail_closed": False, "local_retention_days": 30, "telemetry": False,
                            "audit_retention_days": 0, "receipt_retention_days": 0,
                            "telemetry_connection_string": "",
                            "cell_time_limit_minutes": 0, "kernel_memory_limit_gb": 0,
                            "kernel_max_sessions": 5, "kernel_idle_minutes": 0,
                            "allow_optimize_lakehouse": True, "allow_notebook_packages": True, "forge_animations": True,
                            "allow_staging_cleanup": True, "allow_central_environment": True,
                            "allow_tenant_admin_writes": True, "allowed_run_workspaces": [], "allowed_capacities": []}
TYPES: dict[str, type | tuple[type, ...]] = {"client_id": str, "channel": str, "show_preview": bool, "support_url": str,
                                            "platform": dict, "kernel_process": bool, "auto_update": bool,
                                            "allow_fabric_runs": bool, "allow_replay_samples": bool,
                                            "allowed_tenants": list, "allowed_tenants_fail_closed": bool,
                                            "local_retention_days": int, "telemetry": bool,
                                            "audit_retention_days": int, "receipt_retention_days": int,
                                            "telemetry_connection_string": str,
                                            "cell_time_limit_minutes": (int, float), "kernel_memory_limit_gb": (int, float),
                                            "kernel_max_sessions": (int, float), "kernel_idle_minutes": (int, float),
                                            "allow_optimize_lakehouse": bool, "allow_notebook_packages": bool,
                                            "forge_animations": bool, "allow_staging_cleanup": bool,
                                            "allow_central_environment": bool, "allow_tenant_admin_writes": bool,
                                            "allowed_run_workspaces": list, "allowed_capacities": list}
USER_KEYS: tuple[str, ...] = ("client_id", "channel", "show_preview", "kernel_process", "telemetry",  # support_url is for IT only
             "cell_time_limit_minutes", "kernel_memory_limit_gb", "kernel_max_sessions", "kernel_idle_minutes",
             "forge_animations")
LIMITS = {"cell_time_limit_minutes": 7 * 24 * 60, "kernel_memory_limit_gb": 1024,
          "kernel_max_sessions": 20, "kernel_idle_minutes": 7 * 24 * 60}  # the largest each accepts
GUID_CHARS = set("0123456789abcdefABCDEF-")
# Settings an environment variable can set, between policy and user (load() reads them).
ENV_VARS = {"client_id": "FABRIC_DESKTOP_CLIENT_ID"}


# The SQL page's run limits (SQL-003, sql_exec.py): the smallest and largest each accepts.
SQL_RANGES: dict[str, tuple[int, int]] = {"sql_page_rows": (100, 10_000), "sql_time_limit_minutes": (0, 24 * 60),
                                          "sql_memory_limit_percent": (10, 90), "sql_max_concurrent": (1, 8),
                                          "sql_result_retention_hours": (0, 7 * 24)}
DEFAULTS.update({"sql_page_rows": 1000, "sql_time_limit_minutes": 10, "sql_memory_limit_percent": 60,
                 "sql_max_concurrent": 2, "sql_temp_dir": "", "sql_result_retention_hours": 24})
DEFAULTS["sql_warehouse_writes"] = True
TYPES.update({key: int for key in SQL_RANGES} | {"sql_temp_dir": str, "sql_warehouse_writes": bool})
USER_KEYS += (*SQL_RANGES, "sql_temp_dir", "sql_warehouse_writes")
DEFAULTS.update({"wh_monitoring_views": True, "wh_monitoring_auto": []})
TYPES.update({"wh_monitoring_views": bool, "wh_monitoring_auto": list})
USER_KEYS += ("wh_monitoring_views", "wh_monitoring_auto")
# The SQL page on a Databricks or Snowflake warehouse (WR-1091): false takes away "Don't ask again", so every
# run there asks first. Policy only.
DEFAULTS["sql_platform_remember"] = True
TYPES["sql_platform_remember"] = bool
# Find (Ctrl+K) on every platform (app/ui/find-lists.js, PB-149): the person's switch and IT's.
DEFAULTS["find_platforms"] = True
TYPES["find_platforms"] = bool
USER_KEYS += ("find_platforms",)
# Sending lineage to a catalog (meta/lineage_push.py, WR-695): IT's off switch, and the catalog hosts the person
# said yes to on this PC. The project only names the address; this PC decides whether it may be reached.
DEFAULTS.update({"allow_lineage_send": True, "lineage_hosts": []})
TYPES.update({"allow_lineage_send": bool, "lineage_hosts": list})
# Workspaces whose data stays in Fabric (keep_in_fabric.py): a policy-only list restriction.
KEEP_IN_FABRIC = "keep_in_fabric_workspaces"
DEFAULTS.update({KEEP_IN_FABRIC: []})
TYPES.update({KEEP_IN_FABRIC: list})
USER_KEYS += ("lineage_hosts",)

# Motion and effects (app/ui/motion.js): the visual intensity level and one switch per family.
MOTION_LEVELS = (0, 3)
MOTION_SWITCHES = ("motion_wolf", "motion_sparks", "motion_achievements", "motion_ambient", "motion_follow_system")
# Subtle by default: everyday work stays plain and only achievements celebrate (Chris, 2026-11-09).
# Every switch starts on (Chris, 2026-11-07). A choice someone already saved stays: only people who
# never changed it get the new default.
DEFAULTS.update({"motion_level": 1} | {key: True for key in MOTION_SWITCHES})
TYPES.update({"motion_level": int} | {key: bool for key in MOTION_SWITCHES})
USER_KEYS += ("motion_level", *MOTION_SWITCHES)

# The organization sign-in goes to (auth.Authenticator, organizations.py): empty for the account's own.
# People change it with Switch organization; IT can fix it in the policy file or Group Policy. It widens
# where sign-in goes, so it is LOOSENING: a policy source the person could have written doesn't set it, and
# their own choice stands.
DEFAULTS["sign_in_tenant"] = ""
TYPES["sign_in_tenant"] = str
USER_KEYS += ("sign_in_tenant",)

# The account chosen in the account menu (auth.Authenticator account=): its home_account_id, "<object id>.<tenant
# id>"; "none" once signed out of it; "" before this PC ever chose one. Only the person chooses it: no policy
# source, Group Policy or environment variable sets it (allowed_tenants is how IT limits which accounts may sign in).
DEFAULTS["active_account"] = ""
TYPES["active_account"] = str
USER_KEYS += ("active_account",)
PERSON_ONLY = frozenset({"active_account"})

# Schedules on this PC that also run while signed out of Windows (local_schedules, signed_out_tasks).
# Policy only: the person ticks it per schedule; IT can turn the choice off.
DEFAULTS["allow_signed_out_schedules"] = True
TYPES["allow_signed_out_schedules"] = bool

# Owner coverage's last-used dates (central/core.py note_seen): personal data everyone who reads the
# platform's catalog sees, so it stays off until IT turns it on in the policy file. Policy only.
DEFAULTS["platform_presence"] = False
TYPES["platform_presence"] = bool
# Incident SLA targets (workloads/sla.py checks the shape and says what it ignored).
DEFAULTS["incident_sla"] = {}
TYPES["incident_sla"] = dict
# OneLake writes from notebooks on this PC (lakehouse.write_table, publish). onelake_writes is the
# default for notebooks that don't choose; each notebook can set its own.
CHOICES: dict[str, tuple[str, ...]] = {"onelake_writes": ("local_first", "direct"), "onelake_compression": ("zstd", "snappy")}
DEFAULTS.update({"onelake_writes": "local_first", "onelake_compression": "zstd", "onelake_skip_unchanged": True})
TYPES.update({"onelake_writes": str, "onelake_compression": str, "onelake_skip_unchanged": bool})
USER_KEYS += ("onelake_writes", "onelake_compression", "onelake_skip_unchanged")
# Opening a warehouse by its name, and the Fabric portal tab's full screen (app.js renderFabric).
CHOICES["wh_open_in"] = ("kratosforge", "fabric")
DEFAULTS.update({"wh_open_in": "kratosforge", "fabric_full_screen": False})
TYPES.update({"wh_open_in": str, "fabric_full_screen": bool})
USER_KEYS += ("wh_open_in", "fabric_full_screen")
# Layout (app/ui/features.js applyAppearance): how every page shows the same things; nothing is hidden.
CHOICES.update({"ui_explanations": ("beside", "on_request"), "ui_preview_marks": ("tags", "dots"),
                "ui_density": ("comfortable", "compact")})
DEFAULTS.update({"ui_explanations": "on_request", "ui_preview_marks": "tags", "ui_density": "comfortable"})
TYPES.update({"ui_explanations": str, "ui_preview_marks": str, "ui_density": str})
USER_KEYS += ("ui_explanations", "ui_preview_marks", "ui_density")
# Platform skins (skins.py, docs/skins.md): which skin, by id, and its color mode ("skin" follows the
# skin's own). Appearance only: neither changes engines, connections or projects.
CHOICES["ui_color_mode"] = ("skin", "light", "dark")
DEFAULTS.update({"ui_skin": "kratosforge", "ui_color_mode": "skin"})
TYPES.update({"ui_skin": str, "ui_color_mode": str})
USER_KEYS += ("ui_skin", "ui_color_mode")
# Editor settings (app/ui/editorprefs.js), for notebook cells and SQL editors. The defaults are the
# editors as they were: no wrapping, each editor's own font size (0) and the default keys.
CHOICES.update({"editor_word_wrap": ("off", "notebooks", "sql", "both"), "editor_keys": ("default", "vim")})
EDITOR_FONT_SIZES = (10, 24)  # in px; 0 is each editor's own size
EDITOR_KEY_OVERRIDES_MAX = 100
# One key, or two one after the other with a space between, as a notebook's command mode has (D D).
_EDITOR_STROKE = (r"(?:(?:Mod|Ctrl|Alt|Shift|Meta)-)*(?:[A-Za-z0-9\[\]\\;',./`=\-]|F\d{1,2}|Enter|Space|Backspace|Delete|"
                  r"Home|End|PageUp|PageDown|ArrowUp|ArrowDown|ArrowLeft|ArrowRight|Insert)")
_EDITOR_KEY = re.compile(rf"^{_EDITOR_STROKE}(?: {_EDITOR_STROKE})?$")
_EDITOR_COMMAND = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
DEFAULTS.update({"editor_word_wrap": "off", "editor_font_size": 0, "editor_keys": "default", "editor_key_overrides": {}})
TYPES.update({"editor_word_wrap": str, "editor_font_size": int, "editor_keys": str, "editor_key_overrides": dict})
USER_KEYS += ("editor_word_wrap", "editor_font_size", "editor_keys", "editor_key_overrides")
# Learn (app/ui/learn.js): guidance beside findings. Checks run the same in every mode.
CHOICES["learn_mode"] = ("expert", "professional", "guided")
DEFAULTS["learn_mode"] = "professional"
TYPES["learn_mode"] = str
USER_KEYS += ("learn_mode",)
# Guidance by subject (GD-08): "same" follows learn_mode; another level overrides it for that subject only.
for _subject in ("sql", "notebooks"):
    CHOICES[f"learn_mode_{_subject}"] = ("same", "expert", "professional", "guided")
    DEFAULTS[f"learn_mode_{_subject}"] = "same"
    TYPES[f"learn_mode_{_subject}"] = str
    USER_KEYS += (f"learn_mode_{_subject}",)
# A value saved, or set by policy, under a name a setting no longer has, read as its new name.
RENAMED: dict[str, dict[str, str]] = {"learn_mode": {"focus": "expert", "learning": "guided"}}
# Notebook environments' package source (environments.py): the IT folder of approved wheels first,
# then PyPI only when allow_pypi_packages lets it. Policy only.
DEFAULTS.update({"notebook_package_folder": "", "allow_pypi_packages": True})
TYPES.update({"notebook_package_folder": str, "allow_pypi_packages": bool})
# Databricks Connect (engines/dbconnect.py): whether the app may install its client from the
# hash-pinned lock files, and the package index to fetch them from (empty: the default index).
DEFAULTS.update({"allow_dbconnect_install": True, "dbconnect_index_url": ""})
TYPES.update({"allow_dbconnect_install": bool, "dbconnect_index_url": str})
# Snowpark on this PC (engines/snowpark_local.py): the same for Snowpark Python with local testing.
DEFAULTS.update({"allow_snowpark_install": True, "snowpark_index_url": ""})
TYPES.update({"allow_snowpark_install": bool, "snowpark_index_url": str})
# Read by integrations/policy.py, which decides what each means; listed here so the policy file has
# one list of settings.
INTEGRATION_KEYS = ("integrations", "integrations_max_permissions", "integrations_http", "integrations_extensions",
                    "integrations_editors", "receipt_redactions")
# Read only by the shell (main.rs), which applies them itself; listed so the file has one list of
# settings and policy_problems() can say what the shell will skip.
SHELL_KEYS = ("fabric_view_sign_in_hosts", "register_link_scheme", "engine_download_url", "engine_folder")
# Read by appstudio/policy.py: what App Studio may send to AI models (connections, providers, hosts, sample rows).
APPSTUDIO_KEYS = ("appstudio_models", "appstudio_providers", "appstudio_hosts", "appstudio_sample_rows")
POLICY_KEYS = (*(k for k in DEFAULTS if k not in PERSON_ONLY), *INTEGRATION_KEYS, *APPSTUDIO_KEYS, *SHELL_KEYS)
# Settings that widen what KratosForge trusts or where it sends or fetches things: sign-in hosts, a
# package source, the sign-in app, the organization sign-in goes to, a telemetry or help-desk address,
# the Platform workspaces whose functions run as the person (platform), the catalogs run lineage goes to
# without asking (lineage_hosts), the workspaces whose warehouses get monitoring views without asking
# (wh_monitoring_auto) and the folder query results spill to (sql_temp_dir). Only a source the person
# using the PC couldn't change may set them (Chris, 2026-11-10): from a policy file or Group Policy key
# they could change, or the last good copy in their own profile, they are ignored and reported; that
# source's restrictions still apply, with a warning.
# audit_retention_days and receipt_retention_days: 0 keeps them, otherwise at least this many days.
RETENTION_MIN_DAYS = 30
LOOSENING = ("fabric_view_sign_in_hosts", "dbconnect_index_url", "snowpark_index_url", "notebook_package_folder",
             "client_id", "telemetry_connection_string", "support_url", "audit_retention_days",
             "receipt_retention_days", "sign_in_tenant", "platform", "lineage_hosts", "wh_monitoring_auto",
             "sql_temp_dir")
# No real tenant has the nil GUID, so allowed_tenants of just this lets no account sign in.
NO_TENANT = "00000000-0000-0000-0000-000000000000"
# Lists of ids that allow only what they name (empty: any). A list the policy means to set but can't be read
# takes the nil GUID alone, which names nothing, so nothing is allowed (unlike allowed_tenants, see _restricted).
RUN_ALLOWLISTS = ("allowed_run_workspaces", "allowed_capacities")
ID_LISTS = ("allowed_tenants", *RUN_ALLOWLISTS)
# The restrictions among DEFAULTS, and the value each takes when the policy file or that key can't
# be read. Updates (auto_update, channel) are enforced by the shell, which reads the file itself.
RESTRICTED: dict[str, Any] = {"allow_fabric_runs": False, "allowed_tenants": [NO_TENANT], "show_preview": False,
                              "telemetry": False, "sql_warehouse_writes": False,
                              "wh_monitoring_views": False, "sql_platform_remember": False,
                              "allow_dbconnect_install": False, "allow_snowpark_install": False,
                              "platform_presence": False,
                              "allow_replay_samples": False, "allow_optimize_lakehouse": False,
                              "allow_notebook_packages": False, "allow_pypi_packages": False,
                              "allow_signed_out_schedules": False, "allow_staging_cleanup": False,
                              "allow_central_environment": False, "allow_lineage_send": False,
                              "allow_tenant_admin_writes": False,
                              KEEP_IN_FABRIC: ["*"],
                              **{k: [NO_TENANT] for k in RUN_ALLOWLISTS}}

# What each policy setting does when a policy source sets it, so a new setting can't be added without
# someone deciding (tests/test_policy_classes.py fails until it is listed here):
#   "loosens"    widens what KratosForge trusts, or where it sends or fetches things (LOOSENING; the two
#                SHELL_LOOSENING keys are checked by the shell itself, main.rs and engine_folder.rs)
#   "restricts"  can only take away from what the person could do or choose without it
#   "preference" the person's own choice, which policy may set for them; it reaches nothing the person
#                couldn't choose in Settings
#   "neutral"    policy only, but neither widens trust nor takes anything away; the reason is given
SHELL_LOOSENING = ("engine_download_url", "engine_folder")  # where the engine's code comes from
POLICY_NEUTRAL: dict[str, str] = {
    "local_retention_days": "how long local copies of tables are kept; they can be fetched again, and the person can delete them",
    "incident_sla": "targets an incident is measured against; changes no access",
}
# Off unless IT turns it on, so it isn't in RESTRICTED: a policy source that can't be read would otherwise
# turn it on and lock everyone out, which the 2026-10-18 default rules out. A value of the wrong kind turns it
# on (STRICTEST), as for any other restriction.
TENANTS_FAIL_CLOSED = "allowed_tenants_fail_closed"
STRICTEST: dict[str, Any] = {**RESTRICTED, TENANTS_FAIL_CLOSED: True}
POLICY_RESTRICTS = (*RESTRICTED, TENANTS_FAIL_CLOSED, "auto_update", "register_link_scheme", "integrations",
                    "integrations_max_permissions", "integrations_http", "integrations_extensions",
                    "integrations_editors", "receipt_redactions", "appstudio_models", "appstudio_providers",
                    "appstudio_hosts", "appstudio_sample_rows")


def policy_effect(key: str) -> str:
    """"loosens", "restricts", "preference" or "neutral" for a policy setting (see POLICY_NEUTRAL's comment);
    "" for a name that isn't one."""
    if key in LOOSENING or key in SHELL_LOOSENING:
        return "loosens"
    if key in POLICY_RESTRICTS:
        return "restricts"
    if key in POLICY_NEUTRAL:
        return "neutral"
    return "preference" if key in USER_KEYS and key in POLICY_KEYS else ""


def policy_path() -> Path:
    base = os.environ.get("ProgramData") or os.environ.get("PROGRAMDATA") or "/etc"
    return Path(base) / "FabricDesktop" / "policy.json"


def user_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "FabricDesktop" / "app-settings.json"


def _read(path: Path, for_save: bool = False) -> dict[str, Any]:
    """The person's own settings. A file that can't be parsed (a write cut short, a bad hand edit) is
    moved aside as ``<name>.corrupt-<timestamp>`` rather than left for the next save to overwrite (QA-011).
    One that can't be read (a network folder or drive gone, OneDrive offline, held open) reads as no
    settings, except ``for_save``: then the error is raised, so the save doesn't replace every setting
    in it with the one being changed."""
    try:
        data = json.loads(jsonfile.read_text(path).lstrip("\ufeff"))
        if not isinstance(data, dict):
            raise ValueError("not one JSON object")
    except (ValueError, RecursionError):  # UnicodeDecodeError too; RecursionError: nested too deep to parse
        # Set aside too when it parsed but isn't an object (a list, a number): the next save would replace it.
        try:
            jsonfile.set_aside(path, then="your settings are back to their defaults until you change one")
        except OSError:
            pass
        return {}
    except OSError as exc:
        if for_save and not jsonfile.missing(exc):
            raise
        return {}
    return {k: v for k, v in data.items() if k in DEFAULTS}


def saved_policy_path() -> Path:
    """The last policy file that could be read, kept for when the file later breaks."""
    return user_path().with_name("policy-last-good.json")


def _policy_file(digest: dict[str, str | None] | None = None) -> tuple[dict[str, Any], str | None, bool]:
    """(settings, why the file can't be used, whether the saved copy stands in for it): the policy file's
    settings with Group Policy's (registry_policy.py) laid over them, since a value Group Policy sets wins.
    With ``digest``, also the SHA-256 of the very bytes the file read, as digest["sha256"] (None when it
    couldn't read any), and of Group Policy's settings, as digest["registry_sha256"] (None for none)."""
    data, reason, from_copy, registry, _ = _policy_sources(digest)
    return ({**data, **registry} if registry else data), reason, from_copy


def policy_file_untrusted() -> str | None:
    """Why the policy file can't set LOOSENING settings, or None when only SYSTEM and Administrators
    could have written it (policy_trust.py, the shell's test). Whether the current account can write it
    isn't enough: another account may have created it."""
    from . import policy_trust
    return policy_trust.admin_only(policy_path())


def registry_key_untrusted(lists: list[str]) -> str | None:
    """Why Group Policy's key can't set LOOSENING settings, or None when only SYSTEM and Administrators
    could have written it, its parent and the ``lists`` subkeys it sets them in (policy_trust.py)."""
    from . import policy_trust
    from .policy_schema import REGISTRY_KEY
    why = policy_trust.key_admin_only(REGISTRY_KEY, lists)
    return f"Group Policy's key isn't one only administrators could have written: {why}" if why else None


def _policy_sources(digest: dict[str, str | None] | None = None
                    ) -> tuple[dict[str, Any], str | None, bool, dict[str, Any], dict[str, tuple[list[str], str]]]:
    """The policy file's settings (as _file_policy reads them) and Group Policy's, each without the
    LOOSENING settings unless only administrators could have written that source, and which were left
    out and why ({"file" or "registry": ([keys], why)}). The Group Policy fingerprint is of all it sets.
    While Group Policy can't be read (or a list in it can't), no source sets a LOOSENING setting it may
    manage: what it would say is unknown, and the safe side is the setting's default."""
    from . import registry_policy
    data, reason, from_copy = _file_policy(digest)
    registry, _, unknown = registry_policy.read_all()
    if digest is not None:
        digest["registry_sha256"] = registry_policy.fingerprint(
            {**registry, "(unreadable)": sorted(unknown)} if unknown else registry)
        digest["registry_unreadable"] = ",".join(sorted(unknown)) or None
    if unknown:
        data = {k: v for k, v in data.items() if not (k in LOOSENING and _unknown(k, unknown))}
    ignored: dict[str, tuple[list[str], str]] = {}
    if any(k in data for k in LOOSENING):
        why = ("the last copy of the policy file kept in your profile applies, which you can change" if from_copy
               else policy_file_untrusted())
        if why:
            ignored["file"] = (sorted(k for k in data if k in LOOSENING), why)
            data = {k: v for k, v in data.items() if k not in LOOSENING}
    if any(k in registry for k in LOOSENING):
        why = registry_key_untrusted([k for k in registry if k in LOOSENING and isinstance(registry[k], list)])
        if why:
            ignored["registry"] = (sorted(k for k in registry if k in LOOSENING), why)
            registry = {k: v for k, v in registry.items() if k not in LOOSENING}
    if digest is not None:  # for the record of policy changes (policy_fingerprint, WR-452): names only
        digest["ignored"] = {where: keys for where, (keys, _) in sorted(ignored.items())}  # type: ignore[assignment]
    return data, reason, from_copy, registry, ignored


def _unknown(key: str, unknown: frozenset[str]) -> bool:
    from .registry_policy import ALL
    return key in unknown or (ALL in unknown and key in POLICY_KEYS)


def group_policy_unknown() -> frozenset[str]:
    """The settings Group Policy may set that couldn't be read just now (registry_policy.read_all)."""
    from . import registry_policy
    return registry_policy.read_all()[2]


def _file_policy(digest: dict[str, str | None] | None = None) -> tuple[dict[str, Any], str | None, bool]:
    """The policy file alone, as _policy_file says."""
    path = policy_path()
    saved = saved_policy_path()
    if digest is not None:
        digest["sha256"] = None
    try:
        raw = path.read_bytes()
        if digest is not None:
            digest["sha256"] = hashlib.sha256(raw).hexdigest()
        text = raw.decode("utf-8-sig")
        data = json.loads(text)
    except FileNotFoundError as exc:
        if not jsonfile.missing(exc):  # out of reach (a network folder gone), not removed: the saved copy stays
            return _unusable_policy(path, saved, "can't be reached (the network folder or drive it's on isn't answering)")
        try:  # IT removed the policy: an old copy mustn't come back later
            jsonfile.unlink(saved)
            _REMOVED_COPY_KEPT.discard(saved)
        except OSError as exc:  # held past the wait: the next read tries again; the settings still load
            _REMOVED_COPY_KEPT.add(saved)  # and a broken file meanwhile doesn't fall back on it
            _log.warning("Couldn't remove the saved copy of the removed policy file (%s): %s", saved, exc)
        return {}, None, False
    except RecursionError:
        reason = "can't be read as JSON (it is nested too deeply)"
    except (OSError, ValueError) as exc:
        reason = f"can't be read as JSON ({exc})" if isinstance(exc, ValueError) else f"can't be opened ({exc})"
    else:
        if isinstance(data, dict):
            _save_copy(saved, text)
            return data, None, False
        reason = "must hold one JSON object"
    return _unusable_policy(path, saved, reason)


def _unusable_policy(path: Path, saved: Path, reason: str) -> tuple[dict[str, Any], str | None, bool]:
    """The policy when its file exists but can't be used (``reason``): the last copy that could be read,
    or none of it and every restrictable setting at its most restrictive value."""
    try:
        copy = None if saved in _REMOVED_COPY_KEPT else json.loads(saved.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        copy = None
    if isinstance(copy, dict):
        return copy, (f"{path} {reason}, so the last copy that could be read ({_saved_at(saved)}) applies "
                      "until it's fixed. Ask IT to fix or push the policy file again"), True
    return {}, (f"{path} {reason}, so none of it applies and every setting it can restrict takes its most "
                "restrictive value until it's fixed: no workspace's data is read onto this PC, and no runs in Fabric, "
                "Preview features, telemetry, "
                "external AI tools, package installs, the Optimize lakehouse, KratosForge Environments and data samples "
                "in replay bundles off. "
                "Sign-in still works, and accounts from any tenant can sign in. Ask IT to fix or push the policy "
                "file again"), False


def _save_copy(saved: Path, text: str) -> None:
    try:
        if not (saved.exists() and saved.read_text(encoding="utf-8") == text):
            jsonfile.write_text(saved, text)
        _REMOVED_COPY_KEPT.discard(saved)  # the copy is this policy's now, not the removed one's
    except OSError:  # no copy this time; the policy itself still applies
        pass


def _saved_at(saved: Path) -> str:
    import datetime as dt
    try:
        return "saved " + dt.datetime.fromtimestamp(saved.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
    except OSError:
        return "saved earlier"


def read_policy() -> tuple[dict[str, Any], str | None]:
    """The policy file's settings, and why nothing can stand in for it when it exists but can't be
    read (then every restriction but sign-in takes its most restrictive value). A broken file is replaced by the
    last copy that could be read, as Group Policy keeps its last applied settings. No file: ({}, None)."""
    data, reason, from_copy = _policy_file()
    return data, None if from_copy else reason


def policy_fingerprint() -> dict[str, Any]:
    """What the policy file holds now, for the record of its changes (policy_watch.py): the SHA-256 of
    its bytes, the same as PowerShell's Get-FileHash (None with no file, or one that can't be opened);
    which settings apply ("applied", "last_good" when the saved copy stands in for a broken file,
    "fail_closed" when nothing can, "none" with no file); whether the account running the app
    could change or replace it; and, as ``ignored``, the LOOSENING settings left out because their source
    isn't admin-only ({"file" or "registry": [keys]}; absent when none are)."""
    from . import registry_policy
    path = policy_path()
    digest: dict[str, str | None] = {}
    _, reason, from_copy = _policy_file(digest)  # one read: the hash is of the bytes whose settings apply
    exists = digest["sha256"] is not None or reason is not None
    registry = digest.get("registry_sha256")
    state = ("last_good" if from_copy else "fail_closed" if reason else "applied" if exists or registry
             else "none")
    out = {"sha256": digest["sha256"], "state": state,
           "user_can_change": (exists and user_can_change(path)) or bool(registry and registry_policy.user_can_change()),
           "registry_sha256": registry}
    if digest.get("registry_unreadable"):  # recorded with the change: "*" for the whole key, else list names
        out["registry_unreadable"] = digest["registry_unreadable"]
    if digest.get("ignored"):  # the trust-widening settings left out, by where they were set (WR-452)
        out["ignored"] = digest["ignored"]
    return out


def _restricted(key: str, policy: dict[str, Any], error: str | None) -> bool:
    """``key`` is a restriction the policy file means to set but can't: the file is unreadable, or
    the key has the wrong kind of value."""
    if key not in STRICTEST:
        return False
    if error:  # people can still sign in and work on their PC (Chris, 2026-10-18), unless IT chose otherwise
        return key not in ("allowed_tenants", TENANTS_FAIL_CLOSED)
    if key not in policy:
        return False
    v = policy[key]
    return (not _typed(key, v) or (key in ID_LISTS and not all(isinstance(t, str) for t in v))
            or (key == KEEP_IN_FABRIC and not keep_in_fabric_list_ok(v)))


def keep_in_fabric_list_ok(value: Any) -> bool:
    """keep_in_fabric_workspaces holds only workspace ids (GUIDs) and "*". A name is refused: OneLake
    takes a workspace's name in an address too, so a list of names couldn't be matched safely."""
    return isinstance(value, list) and all(isinstance(t, str) and (t == "*" or valid_client_id(t)) for t in value)


def built_in_client_id() -> str:
    env = os.environ.get("FABRIC_DESKTOP_BUILTIN_CLIENT_ID", "")
    if env:
        return env
    info = _read_engine_info()
    return str(info.get("client_id") or "")


def _read_engine_info() -> dict[str, Any]:
    try:
        return json.loads(Path(sys.executable).with_name("engine.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def package_folder_problem(folder: str) -> str | None:
    """Why ``folder`` can't be the approved wheel folder, or None. It has to be a full path (a drive
    or a \\\\server\\share), never a web address: pip would read a URL as an index to download from."""
    if "://" in folder or folder.lower().startswith(("http:", "https:", "file:")):
        return "is a web address, not a folder"
    if not (PureWindowsPath(folder).is_absolute() or PurePosixPath(folder).is_absolute()):
        return "isn't a full path (like D:\\wheels or \\\\server\\wheels)"
    return None


# What the problems below say about sign-in when the tenant list can't be read, and what they say instead
# when IT chose that sign-in fails closed then (allowed_tenants_fail_closed).
_SIGN_IN_REFUSED = "Sign-in is refused until it can be read, as IT chose with allowed_tenants_fail_closed."
_SIGN_IN_WORDS = (("Sign-in still works, and accounts from any tenant can sign in.", _SIGN_IN_REFUSED),
                  ("Sign-in still works.", _SIGN_IN_REFUSED),
                  (("so the restriction it sets may not apply. Until the key can be read, allowed_tenants comes from "
                   "the policy file or its default."), "so " + _SIGN_IN_REFUSED[0].lower() + _SIGN_IN_REFUSED[1:]))


def policy_problems() -> list[str]:
    """What in the organization's policy file is ignored or restricted, and why; empty when all of it applies."""
    problems = _policy_problems()
    if not tenant_list_unreadable():
        return problems
    out = []
    for problem in problems:
        for said, instead in _SIGN_IN_WORDS:
            problem = problem.replace(said, instead)
        out.append(problem)
    return out


def _policy_problems() -> list[str]:
    from . import registry_policy
    file_data, reason, from_copy, registry, ignored = _policy_sources()
    data = {**file_data, **registry}
    _, left_out = registry_policy.read()
    if reason and not from_copy:
        return [reason, *left_out]
    problems = [reason] if reason else []
    problems += left_out
    for where, (keys, cause) in ignored.items():
        fix = ("Ask IT to reset the Group Policy key's permissions so only administrators can change it" if where == "registry"
               else "Ask IT to push policy.json as SYSTEM (Intune, Group Policy) or from an elevated prompt")
        problems.append(f"{', '.join(keys)} {'is' if len(keys) == 1 else 'are'} ignored, because only a source only "
                        f"administrators could have written may widen what KratosForge trusts, and {cause}. {fix}. "
                        "Its restrictions still apply")
    if not from_copy and user_can_change(policy_path()):
        problems.append(f"{policy_path()} can be changed by the account you're signed in to this PC with, so "
                        "anyone using it can change what it allows. Ask IT to push it so only administrators can change it")
    if registry and registry_policy.user_can_change():
        problems.append("The Group Policy settings (HKLM\\Software\\Policies\\KratosBI\\KratosForge) can be changed by "
                        "the account you're signed in to this PC with, so anyone using it can change what they allow. "
                        "Ask IT to reset that key's permissions so only administrators can change it")
    for key, value in data.items():
        first = len(problems)
        if key not in POLICY_KEYS:
            problems.append(f"{one_line(key, 80)} isn't a setting (settings: {', '.join(POLICY_KEYS)}). "
                            "Ask IT to remove it from the policy file")
        elif key in INTEGRATION_KEYS or key in APPSTUDIO_KEYS:
            continue  # integrations/policy.py and appstudio/policy.py check these, below
        elif key == "fabric_view_sign_in_hosts":
            problems.extend(_sign_in_host_problems(value))
        elif key == "engine_download_url":
            problems.extend(_engine_url_problems(value, data.get("auto_update")))
        elif key == "engine_folder":
            problems.extend(_engine_folder_problems(value, data.get("auto_update")))
        elif key == "notebook_package_folder" and isinstance(value, str) and value:
            why = package_folder_problem(value)
            if why:
                problems.append(f"notebook_package_folder {why}, so notebook packages can't be installed until it's fixed")
        elif key == "register_link_scheme":
            if not isinstance(value, bool):
                problems.append(f"register_link_scheme should be bool, not {type(value).__name__}, so the app keeps "
                                "registering kratosforge:// links")
        elif not _typed(key, value):
            kind = TYPES[key]
            name = " or ".join(t.__name__ for t in kind) if isinstance(kind, tuple) else kind.__name__
            problems.append(f"{key} should be {name}, not {type(value).__name__}"
                            + (", so it takes its most restrictive value" if key in RESTRICTED else ""))
        elif key == "channel" and value not in CHANNELS:
            problems.append(f"channel must be one of {', '.join(CHANNELS)}")
        elif key in CHOICES and value not in (*CHOICES[key], *RENAMED.get(key, {})):
            problems.append(f"{key} must be one of {', '.join(CHOICES[key])}")
        elif key == "editor_font_size" and value and not EDITOR_FONT_SIZES[0] <= value <= EDITOR_FONT_SIZES[1]:
            problems.append(f"editor_font_size must be 0 (each editor's own size) or {EDITOR_FONT_SIZES[0]} to "
                            f"{EDITOR_FONT_SIZES[1]}")
        elif key == "editor_key_overrides" and _editor_keys_problem(value):
            problems.append(f"editor_key_overrides {_editor_keys_problem(value)}")
        elif key == "motion_level" and not MOTION_LEVELS[0] <= value <= MOTION_LEVELS[1]:
            problems.append(f"motion_level must be between {MOTION_LEVELS[0]} and {MOTION_LEVELS[1]}")
        elif key in SQL_RANGES and not SQL_RANGES[key][0] <= value <= SQL_RANGES[key][1]:
            problems.append(f"{key} must be between {SQL_RANGES[key][0]} and {SQL_RANGES[key][1]}")
        elif key == "client_id" and value and not valid_client_id(value):
            problems.append("client_id isn't an app (client) ID")
        elif key == "ui_skin" and not _skin_id(value):
            problems.append("ui_skin must be a skin id: lower-case letters, digits or hyphens")
        elif key in ("audit_retention_days", "receipt_retention_days") and value != 0 and value < RETENTION_MIN_DAYS:
            problems.append(f"{key} is 0 (keep them) or at least {RETENTION_MIN_DAYS} days")
        elif key == "local_retention_days" and value < 0:
            problems.append("local_retention_days can't be negative (0 keeps local copies)")
        elif key in LIMITS and not 0 <= value <= LIMITS[key]:
            problems.append(f"{key} must be between 0 and {LIMITS[key]} (0 for no limit)")
        elif key == "telemetry_connection_string" and value and not _telemetry_target(value):
            problems.append("telemetry_connection_string isn't an Application Insights connection string "
                            "(InstrumentationKey=...;IngestionEndpoint=https://...)")
        elif key == "sign_in_tenant" and value and not _sign_in_tenant(value):
            problems.append("sign_in_tenant must be a tenant id like 11111111-2222-3333-4444-555555555555 or a "
                            "domain like northwind.com, so sign-in goes to the account's own organization")
        elif key == "allowed_tenants" and not all(isinstance(t, str) and valid_client_id(t) for t in value):
            problems.append("allowed_tenants must list tenant ids, like 11111111-2222-3333-4444-555555555555"
                            + ("; with other values in it, no account can sign in"
                               if not all(isinstance(t, str) for t in value) else ""))
        elif key == KEEP_IN_FABRIC and not keep_in_fabric_list_ok(value):
            problems.append("keep_in_fabric_workspaces must list workspace ids, like 11111111-2222-3333-4444-555555555555, "
                            'or "*" for every workspace; until it does, every workspace is kept in Fabric')
        elif key in RUN_ALLOWLISTS and not all(isinstance(t, str) and valid_client_id(t) for t in value):
            what = "workspace" if key == "allowed_run_workspaces" else "capacity"
            problems.append(f"{key} must list {what} ids, like 11111111-2222-3333-4444-555555555555"
                            + ("; with other values in it, nothing can run in Fabric"
                               if not all(isinstance(t, str) for t in value) else
                               f"; a {what} named another way never matches, so it isn't allowed"))
        elif key == "incident_sla":
            from .workloads.sla import targets
            problems.extend(targets(value)[1])
        for i in range(first, len(problems)):  # each says what IT can do about it
            if "Ask IT" not in problems[i]:
                problems[i] = _with_fix(problems[i], ask_it(key))
    if any(key in data for key in INTEGRATION_KEYS):
        from .integrations import policy as integrations_policy
        problems += [_fix(p) for p in integrations_policy.current()["problems"]]
    if any(key in data for key in APPSTUDIO_KEYS):
        from .appstudio import policy as appstudio_policy
        problems += [_fix(p) for p in appstudio_policy.current()["problems"]]
    return problems


def _fix(problem: str) -> str:
    """``problem`` (one that starts with its setting's key) with what IT can do about it."""
    key = problem.split(" ", 1)[0]
    return problem if key not in POLICY_KEYS or "Ask IT" in problem else _with_fix(problem, ask_it(key))


def _with_fix(problem: str, fix: str) -> str:
    """``problem`` as one sentence, then ``fix``: a problem that already ends in a full stop keeps just the one."""
    return f"{problem.rstrip().rstrip('.')}. {fix}"


def dns_name(host: str) -> bool:
    """An exact DNS host name, as the shell's dns_name() in main.rs accepts it: two or more labels of
    letters, digits and inner hyphens, at most 63 each and 253 in all, not ending in a number. No
    wildcard, scheme, port, path, user name or trailing dot; non-ASCII names in their xn-- form."""
    labels = host.split(".")
    return (len(host) <= 253 and len(labels) >= 2 and not labels[-1].isdigit()
            and all(0 < len(l) <= 63 and not l.startswith("-") and not l.endswith("-")
                    and all(c.isascii() and (c.isalnum() or c == "-") for c in l) for l in labels))


def _sign_in_host_problems(value: Any) -> list[str]:
    """What the shell skips in fabric_view_sign_in_hosts (it reads the key itself)."""
    if not isinstance(value, list):
        return [(f"fabric_view_sign_in_hosts should be a list of host names, not {type(value).__name__}, "
                "so the Fabric view opens no extra sign-in hosts")]
    bad = [v for v in value if not (isinstance(v, str) and dns_name(v))]
    problems = [f"fabric_view_sign_in_hosts: {json.dumps(v)} isn't a host name like adfs.contoso.com "
                "(no *, https://, port or path), so it's skipped" for v in bad]
    ignored = os.environ.get("FABRIC_DESKTOP_SIGN_IN_HOSTS_IGNORED", "")  # the shell's own check, at start
    if ignored:
        problems.append(f"fabric_view_sign_in_hosts: {ignored}. Ask IT to push policy.json as SYSTEM (Intune, Group "
                        "Policy) or from an elevated prompt, so only administrators can change it")
    return problems


def engine_url_ok(url: str) -> bool:
    """An engine folder as the shell's policy_engine_url() in main.rs accepts it: https, a host name
    with an optional port, and no user name, query, fragment, backslash, space or % escape."""
    if not url.startswith("https://") or not url.isascii() or any(c in url for c in " ?#@\\%"):
        return False
    if any(ord(c) < 32 or ord(c) == 127 for c in url):
        return False
    host, _, port = url[len("https://"):].split("/", 1)[0].partition(":")
    return dns_name(host) and (not _ or (port.isdigit() and len(port) <= 5))


def _engine_url_problems(value: Any, auto_update: Any) -> list[str]:
    """What the shell skips in engine_download_url (it reads the key itself)."""
    if not (isinstance(value, str) and engine_url_ok(value.strip())):
        return [(f"engine_download_url: {json.dumps(value)} isn't an https folder address like "
                "https://files.contoso.com/kratosforge (no user name, ? or #), so the engine comes from GitHub")]
    if auto_update is not False:
        return [('engine_download_url is used only with "auto_update": false, so the engine comes from GitHub. '
                 + _auto_update_fix("engine_download_url", auto_update))]
    ignored = os.environ.get("FABRIC_DESKTOP_ENGINE_URL_IGNORED", "")  # the shell's own check, at start
    if ignored:
        return [(f"engine_download_url is ignored, so the engine comes from GitHub: {ignored}. Ask IT to push "
                "policy.json as SYSTEM (Intune, Group Policy) or from an elevated prompt, so only administrators can change it")]
    return []


def _engine_folder_problems(value: Any, auto_update: Any) -> list[str]:
    """What the shell refuses in engine_folder (Preview; it reads the key and checks the folder's
    permissions itself, engine_folder.rs). The app then doesn't start its engine, so say why here too."""
    text = value.strip() if isinstance(value, str) else ""
    parts = text.split("\\")
    if not (len(text) >= 3 and text[0].isascii() and text[0].isalpha() and text[1:3] == ":\\"
            and "/" not in text and not any(p in (".", "..") for p in parts)
            and not any(ord(c) < 32 or ord(c) == 127 for c in text)):
        return [(f"engine_folder: {json.dumps(value)} isn't a full folder path on this PC like "
                 "C:\\Program Files\\KratosForge\\engine, so the engine can't start until it's fixed")]
    if auto_update is not False:
        return [('engine_folder is used only with "auto_update": false, so the engine can\'t start until that is set. '
                 + _auto_update_fix("engine_folder", auto_update))]
    ignored = os.environ.get("FABRIC_DESKTOP_ENGINE_FOLDER_IGNORED", "")  # the shell's own check, at start
    if ignored:
        return [f"engine_folder is ignored, because {ignored}"]
    return []


def user_can_change(path: Path) -> bool:
    """Whether the account running the app can change or replace ``path``: write it, delete it, or
    take over its permissions or its folder's (the folder's owner can do all of these). An
    administrator, who can change it anyway, isn't counted. Only a warning: the engine itself is in
    the person's own profile, so the policy file stops mistakes, not someone set on getting round
    it (security.md)."""
    try:
        if not path.is_file():
            return False
        if sys.platform == "win32":
            return _windows_can_change(path)
        if os.geteuid() == 0:
            return False
        folder = path.parent
        return (os.access(path, os.W_OK) or os.stat(path).st_uid == os.geteuid()
                or os.stat(folder).st_uid == os.geteuid()
                or (os.access(folder, os.W_OK) and not os.stat(folder).st_mode & 0o1000))
    except (OSError, AttributeError):
        return False


# Rights that let someone change or replace a file without writing to it first. Creating files in
# the folder isn't one: everyone may create files under %ProgramData%, but not replace IT's file.
_FILE_RIGHTS = (0x2, 0x10000, 0x40000, 0x80000)  # FILE_WRITE_DATA, DELETE, WRITE_DAC, WRITE_OWNER
_FOLDER_RIGHTS = (0x40, 0x40000, 0x80000)  # FILE_DELETE_CHILD, WRITE_DAC, WRITE_OWNER


def _windows_can_change(path: Path) -> bool:
    import ctypes
    from ctypes import wintypes
    if ctypes.windll.shell32.IsUserAnAdmin():  # type: ignore[attr-defined]  # Windows-only
        return False
    create = ctypes.windll.kernel32.CreateFileW  # type: ignore[attr-defined]  # Windows-only
    create.restype = wintypes.HANDLE
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                       wintypes.DWORD, wintypes.HANDLE)
    invalid = wintypes.HANDLE(-1).value

    def opens(target: Path, access: int) -> bool:
        # Opening only asks for the right; nothing is written. Share everything so IT's push isn't blocked.
        handle = create(str(target), access, 0x7, None, 3, 0x02000000, None)  # OPEN_EXISTING, BACKUP_SEMANTICS
        if handle in (None, invalid):
            return False
        ctypes.windll.kernel32.CloseHandle(handle)  # type: ignore[attr-defined]  # Windows-only
        return True
    return (any(opens(path, right) for right in _FILE_RIGHTS)
            or any(opens(path.parent, right) for right in _FOLDER_RIGHTS))


def _typed(key: str, value: Any) -> bool:
    """``value`` has the type ``key`` needs (true and false don't count as numbers)."""
    if isinstance(value, bool) and TYPES[key] is not bool:
        return False
    return isinstance(value, TYPES[key])


def _in_range(key: str, value: Any) -> bool:
    if key == "local_retention_days":
        return value >= 0
    if key in ("audit_retention_days", "receipt_retention_days"):
        return value == 0 or value >= RETENTION_MIN_DAYS
    if key in LIMITS:
        return 0 <= value <= LIMITS[key]
    if key in SQL_RANGES:  # from any source: an out-of-range policy value never applies (policy_problems says so)
        return SQL_RANGES[key][0] <= value <= SQL_RANGES[key][1]
    if key == "motion_level":
        return MOTION_LEVELS[0] <= value <= MOTION_LEVELS[1]
    if key in CHOICES:
        return value in CHOICES[key]
    if key == "ui_skin":
        return _skin_id(value)
    if key == "sign_in_tenant":
        return _sign_in_tenant(value)
    if key == "editor_font_size":
        return value == 0 or EDITOR_FONT_SIZES[0] <= value <= EDITOR_FONT_SIZES[1]
    if key == "editor_key_overrides":
        return _editor_keys_problem(value) is None
    return True


def _sign_in_tenant(value: Any) -> bool:
    from .organizations import normalize
    try:
        return isinstance(value, str) and bool(normalize(value))
    except ValueError:
        return False


def _skin_id(value: Any) -> bool:
    from .skins import _ID
    return isinstance(value, str) and bool(_ID.fullmatch(value))


def _telemetry_target(text: str) -> bool:
    from .telemetry import valid_connection_string
    return valid_connection_string(text)


def policy_source(key: str) -> str:
    """Which of the organization's sources sets ``key``, in words for a message: "Group Policy" when a value
    Group Policy sets for it applies, which includes each on/off restriction's most restrictive value while
    Group Policy's whole key can't be read. Otherwise "the policy file": when only the file sets it, when
    neither does, when the file can't be read and the restriction takes its most restrictive value, when
    Group Policy's value for a LOOSENING setting is ignored because its key isn't admin-only, and when
    the list subkey for ``key`` can't be read (what Group Policy sets for it is then unknown and not used)."""
    return "Group Policy" if key in _policy_sources()[3] else "the policy file"


def _auto_update_fix(key: str, auto_update: Any) -> str:
    """What IT can do when ``key`` (engine_download_url or engine_folder) is set without "auto_update": false:
    set auto_update where it is set (that source wins), or where ``key`` is when it isn't set anywhere; or
    remove ``key``, from where it is when that's elsewhere."""
    there = policy_source(key)
    where = policy_source("auto_update") if auto_update is not None else there
    return f"Ask IT to set auto_update to false in {where}, or to remove {key}" + ("" if where == there else f" from {there}")


def ask_it(key: str) -> str:
    """What IT can do about a setting the organization fixed, as a sentence for an error message."""
    return f"Ask IT to change {key} in {policy_source(key)}."


def tenant_list_unreadable() -> bool:
    """IT chose that sign-in fails closed (allowed_tenants_fail_closed) and the tenant list can't be read just
    now: the policy file can't be read and no saved copy stands in, or Group Policy's key or its
    allowed_tenants subkey can't be. Read again each time, so a passing error clears."""
    if not value(TENANTS_FAIL_CLOSED):
        return False
    _, error = read_policy()
    return bool(error) or _unknown("allowed_tenants", group_policy_unknown())


def tenant_allowed(tenant_id: str | None) -> bool:
    """Whether the organization lets people sign in to this tenant (any, unless policy lists some; none while
    the list can't be read, when IT chose that)."""
    if tenant_list_unreadable():
        return False
    allowed = [t.lower() for t in value("allowed_tenants") or []]
    return not allowed or (tenant_id or "").lower() in allowed


def valid_client_id(value: str) -> bool:
    value = value.strip()
    return len(value) == 36 and set(value) <= GUID_CHARS and value.count("-") == 4


def load() -> dict[str, Any]:
    """Each setting's value and where it came from: policy, environment, user, built_in or default."""
    policy, error = read_policy()
    user = _read(user_path())
    unknown = group_policy_unknown()
    out: dict[str, Any] = {}
    for key, default in DEFAULTS.items():
        if key not in PERSON_ONLY and _restricted(key, policy, error):
            out[key] = {"value": STRICTEST[key], "source": "policy"}
            continue
        candidates = [] if key in PERSON_ONLY else [("policy", policy.get(key))]
        # What Group Policy says about a LOOSENING setting is unknown: neither the environment nor the person's
        # own value takes its place, as the policy file's doesn't (_policy_sources), so it takes its default.
        held = bool(unknown) and key in LOOSENING and _unknown(key, unknown)
        if key in ENV_VARS and not held:
            candidates.append(("environment", os.environ.get(ENV_VARS[key])))
        if key in USER_KEYS and not held:
            candidates.append(("user", user.get(key)))
        if key == "client_id":
            candidates.append(("built_in", built_in_client_id()))
        value, source = default, "default"
        for where, candidate in candidates:
            candidate = RENAMED.get(key, {}).get(candidate, candidate) if isinstance(candidate, str) else candidate
            if key == "client_id" and where != "policy" and not valid_client_id(str(candidate or "")):
                continue  # a hand-edited ID that isn't one would only break sign-in. A bad policy value still
                #           locks it (policy_problems names it): a typo there never hands the choice back
            if candidate not in (None, "") and _typed(key, candidate) and _in_range(key, candidate):
                value, source = candidate, where
                break
        if key == "channel" and value not in CHANNELS:
            value, source = default, "default"
        out[key] = {"value": value, "source": source}
    # The first motion switch turned off means Off: from the organization's policy always (unless it
    # sets motion_level itself), from the person's own choice unless they chose a level since.
    legacy, level = out["forge_animations"], out["motion_level"]
    if legacy["value"] is False and (
            (legacy["source"] == "policy" and level["source"] != "policy")
            or (legacy["source"] == "user" and level["source"] == "default")):
        out["motion_level"] = {"value": 0, "source": legacy["source"]}
    return out


def value(key: str) -> Any:
    return load()[key]["value"]


def save(changes: dict[str, Any]) -> dict[str, Any]:
    """Saves this person's choices. A setting the organization fixed can't be changed here."""
    current = load()
    user = _read(user_path(), for_save=True)
    unknown = group_policy_unknown()
    for key, new in changes.items():
        if key not in USER_KEYS:
            raise ValueError(f"{key} is not a setting you can change")
        if unknown and _unknown(key, unknown) and not (key in RESTRICTED and new == RESTRICTED[key]):
            # What Group Policy says about it is unknown: it stays as it is, unless it's made stricter.
            from .registry_policy import ALL
            if ALL in unknown:
                raise ValueError(f"Group Policy on this PC couldn't be read, and it may set {key}, so {key} can only be "
                                 "made stricter until Group Policy can be read. Try again later. If it doesn't clear, "
                                 "ask IT to check that this PC can read the Group Policy key.")
            raise ValueError(f"Group Policy on this PC sets {key}, but KratosForge can't read or use its value, so {key} "
                             + ("can only be made stricter" if key in RESTRICTED else "can't be changed here")
                             + f" until IT fixes it. Ask IT to check {key} in Group Policy.")
        if current[key]["source"] == "policy":
            raise ValueError(f"Your organization sets {key}, so it can't be changed here. {ask_it(key)}")
        if current[key]["source"] == "environment":
            # Saving would say Saved for a value that never applies: the variable wins over this file.
            raise ValueError(f"The {ENV_VARS[key]} environment variable sets {key} on this PC, so a value saved "
                             f"here wouldn't be used. Remove the variable and restart KratosForge to set it here")
        if key == "channel" and new not in CHANNELS:
            raise ValueError(f"channel must be one of {', '.join(CHANNELS)}")
        if key in CHOICES and new not in (None, "", *CHOICES[key]):
            raise ValueError(f"{key} must be one of {', '.join(CHOICES[key])}")
        if key == "sign_in_tenant" and new not in (None, ""):
            from .organizations import normalize
            new = normalize(new)
        if key == "ui_skin" and new not in (None, "") and not _skin_id(new):
            raise ValueError("ui_skin must be a skin id: lower-case letters, digits or hyphens")
        if key in SQL_RANGES:
            new = _sql_number(key, new)
        if key == "sql_temp_dir":
            new = _sql_folder(new)
        if key == "client_id":
            new = str(new or "").strip()
            if new and not valid_client_id(new):
                raise ValueError("That isn't an app (client) ID. It looks like 00000000-0000-0000-0000-000000000000.")
        if key in ("show_preview", "kernel_process", "telemetry", "forge_animations", "onelake_skip_unchanged", *MOTION_SWITCHES):
            new = bool(new)
        if key == "motion_level" and new is not None and (
                isinstance(new, bool) or not isinstance(new, int) or not MOTION_LEVELS[0] <= new <= MOTION_LEVELS[1]):
            raise ValueError(f"motion_level must be a whole number from {MOTION_LEVELS[0]} to {MOTION_LEVELS[1]}")
        if key in LIMITS:
            new = _limit(key, new)
        if key == "editor_font_size" and new not in (None, ""):
            if isinstance(new, bool) or not isinstance(new, int) or (new and not EDITOR_FONT_SIZES[0] <= new <= EDITOR_FONT_SIZES[1]):
                raise ValueError(f"editor_font_size must be 0 (each editor's own size) or a whole number from "
                                 f"{EDITOR_FONT_SIZES[0]} to {EDITOR_FONT_SIZES[1]}")
            new = new or None
        if key == "editor_key_overrides" and new not in (None, ""):
            if (why := _editor_keys_problem(new)) is not None:
                raise ValueError(f"editor_key_overrides {why}")
            new = new or None
        if new in (None, ""):
            user.pop(key, None)
        else:
            user[key] = new
    jsonfile.write_json(user_path(), user)  # readers see the old file or the new one, never half (QA-011)
    return load()


def _editor_keys_problem(value: Any) -> str | None:
    """Why ``value`` isn't an editor_key_overrides map (command id to a CodeMirror key, such as "Mod-Shift-f"),
    or None when it is one. Which keys are free is the editor's to say (editorprefs.js); this checks the shape."""
    if not isinstance(value, dict):
        return f"should be a map of command to key, not {type(value).__name__}"
    if len(value) > EDITOR_KEY_OVERRIDES_MAX:
        return f"can change at most {EDITOR_KEY_OVERRIDES_MAX} keys"
    for command, key in value.items():
        if not isinstance(command, str) or not _EDITOR_COMMAND.fullmatch(command):
            return f"has a command name that isn't one: {str(command)[:40]!r}"
        if not isinstance(key, str) or len(key) > 64 or not _EDITOR_KEY.fullmatch(key):  # 64: no repeated-modifier walls
            return f"has a key for {command} that isn't one, such as Mod-Shift-f: {str(key)[:40]!r}"
    return None


def _limit(key: str, new: Any) -> float | None:
    """A limit setting: a number from 0 (no limit, not stored) to LIMITS[key]."""
    try:
        n = float(new or 0)
    except (TypeError, ValueError):
        raise ValueError(f"{key} must be a number") from None
    if not 0 <= n <= LIMITS[key]:
        raise ValueError(f"{key} must be between 0 and {LIMITS[key]}")
    return n or None


def _sql_number(key: str, new: Any) -> int | None:
    """An SQL page limit: a whole number in SQL_RANGES[key]; empty goes back to the default."""
    if new in (None, ""):
        return None
    try:
        n = int(new)
    except (TypeError, ValueError):
        raise ValueError(f"{key} must be a whole number") from None
    low, high = SQL_RANGES[key]
    if not low <= n <= high:
        raise ValueError(f"{key} must be between {low} and {high}")
    return n


def _sql_folder(new: Any) -> str:
    """The SQL page's temp folder: an absolute folder path, or empty for the default."""
    text = str(new or "").strip()
    if text and not Path(text).is_absolute():
        raise ValueError("sql_temp_dir must be a full folder path, like C:\\Temp\\FabricDesktop")
    from . import known_folders
    if text and (refusal := known_folders.onedrive_refusal(text, "the SQL page's results and spill files")):
        raise ValueError(refusal)
    return text


def sql_limits() -> dict[str, Any]:
    """The SQL page's limits as they apply now: a value out of range (an old file, a typo) falls
    back to the default."""
    out: dict[str, Any] = {}
    settings = load()
    for key in (*SQL_RANGES, "sql_temp_dir"):
        v = settings[key]["value"]
        if key in SQL_RANGES and not SQL_RANGES[key][0] <= v <= SQL_RANGES[key][1]:
            v = DEFAULTS[key]
        out[key] = v
    # The organization's limit is a ceiling: a caller's own time limit may be shorter, never longer.
    out["sql_time_limit_by_policy"] = settings["sql_time_limit_minutes"]["source"] == "policy"
    return out
