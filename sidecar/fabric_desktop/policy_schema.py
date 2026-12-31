"""Every setting the policy file takes, described once: its kind, its allowed values and a sentence for IT.

``app_settings.POLICY_KEYS`` is the list of settings the app reads from policy; this module says, for
each, what an administrator sees in a template. The kind comes from app_settings' own TYPES, CHOICES
and ranges wherever it has them, so a type changed there changes here. The tests fail when a policy
key has no entry here, or an entry names a key the app doesn't read (tests/test_policy_schema.py).

Kinds:
    bool   true or false
    enum   one of ``choices``
    int    a whole number from ``low`` to ``high``
    text   a string
    list   a list of strings
    json   a structured value (an object, or a list of objects); only the policy file can hold it
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from . import app_settings as s


@dataclass(frozen=True)
class Setting:
    key: str
    kind: str
    category: str
    text: str
    choices: tuple[str, ...] = ()
    low: int = 0
    high: int = 0
    user: bool = False  # the person can also set it in Settings; policy then fixes it


CATEGORIES = {
    "signin": "Sign-in and updates",
    "fabric": "Fabric, data and privacy",
    "notebooks": "Notebooks",
    "packages": "Packages",
    "sql": "SQL and Warehouse",
    "integrations": "AI tools and editors",
    "appstudio": "App Studio",
    "appearance": "Appearance and guidance",
}

# key -> (category, the sentence IT reads). Kinds and limits come from app_settings below.
_TEXT: dict[str, tuple[str, str]] = {
    "client_id": ("signin", "The Microsoft Entra app (client) ID the app signs in with, for an organization that uses its own app registration."),
    "channel": ("signin", "Which release the app updates to: stable or preview."),
    "auto_update": ("signin", "False stops the app updating itself; IT then rolls out new builds."),
    "allowed_tenants": ("signin", "Microsoft Entra tenant IDs people may sign in to. Any other account is signed out again."),
    "allowed_tenants_fail_closed": ("signin", "True refuses sign-in while the list of allowed tenants can't be read (the policy file, this Group Policy key or its allowed_tenants subkey). Off by default: people can still sign in then."),
    "sign_in_tenant": ("signin", "The organization sign-in goes to, as a tenant ID or a domain like northwind.com, for guest (B2B) accounts working in the company that invited them. Trusted only from an admin-only source."),
    "support_url": ("signin", "Where Report a problem goes: an https link or a mailto: address."),
    "engine_download_url": ("signin", "An https folder the app downloads its engine from instead of GitHub, with auto_update false. Read by the app itself; trusted only when the policy file is admin-only."),
    "register_link_scheme": ("signin", "False stops the app registering kratosforge:// links for the Windows user, and removes a registration it made."),
    "fabric_view_sign_in_hosts": ("signin", "Exact host names of the organization's own identity provider (AD FS, Okta, Ping) that the Fabric view may open during sign-in."),
    "show_preview": ("signin", "Whether features still in preview are shown."),
    "telemetry": ("fabric", "Whether daily usage counts are sent. Off unless turned on."),
    "telemetry_connection_string": ("fabric", "An Application Insights connection string, so usage data goes to the organization's own Azure Monitor."),
    "allow_fabric_runs": ("fabric", "False stops the app starting jobs on Fabric capacity; work stays on the PC."),
    "allow_staging_cleanup": ("fabric", "False stops the Estate X-ray deleting leftover Dataflow Gen2 staging lakehouses; it still lists them."),
    "allow_optimize_lakehouse": ("fabric", "False stops Optimize creating, connecting to or writing to a shared optimization lakehouse."),
    "allow_central_environment": ("fabric", "False stops the app creating, adopting, connecting to or checking a KratosForge Environment."),
    "allow_tenant_admin_writes": ("fabric", "False stops the app making changes for the whole organization with Fabric's admin API, such as creating a domain in Fabric. Reads still work."),
    "allowed_run_workspaces": ("fabric", "Workspace IDs the app may start Fabric jobs and Spark sessions in. Any other workspace is refused before anything is sent. Empty: any."),
    "allowed_capacities": ("fabric", "Capacity IDs those jobs may run on, checked against the workspace's capacity before a run starts. Empty: any."),
    "allow_replay_samples": ("fabric", "False removes the sample of input data from replay bundles, so a bundle never holds lakehouse data."),
    "keep_in_fabric_workspaces": ("fabric", "Workspace IDs whose data KratosForge never reads onto this PC, or * for every workspace (Preview). Work there runs in Fabric. A guardrail, not a boundary: Fabric's own access decides who can read the data."),
    "allow_lineage_send": ("fabric", "False stops the app sending run lineage to a catalog address a project sets; the export to a file still works."),
    "lineage_hosts": ("fabric", "Catalog host names this PC sends run lineage to without asking. Set here, people can't add others."),
    "allow_signed_out_schedules": ("fabric", "False stops people setting schedules on this PC to run while they're signed out of Windows."),
    "platform_presence": ("fabric", "True records owners' last-used dates in the platform catalog, which everyone who reads the catalog sees."),
    "platform": ("fabric", "The organization's Platform workspaces, so every PC joins the same platform."),
    "incident_sla": ("fabric", "Minutes to acknowledge and resolve an incident, per priority."),
    "local_retention_days": ("fabric", "Days unused before local copies of lakehouse data are deleted; 0 keeps them."),
    "audit_retention_days": ("fabric", "Days the audit trails on this PC are kept: at least 30. They are kept when it isn't set (or is 0 in the policy file). Trusted only from an admin-only source."),
    "receipt_retention_days": ("fabric", "Days run receipts are kept: at least 30. They are kept when it isn't set (or is 0 in the policy file). Trusted only from an admin-only source."),
    "onelake_writes": ("fabric", "local_first stages a notebook's table writes on the PC and uploads them in the background; direct writes each one to OneLake before the next line runs."),
    "onelake_compression": ("fabric", "The Parquet codec for tables written to OneLake: zstd or snappy."),
    "onelake_skip_unchanged": ("fabric", "Whether an overwrite whose rows match what the app last wrote uploads nothing."),
    "kernel_process": ("notebooks", "Whether each notebook's cells run in a Python process of their own."),
    "cell_time_limit_minutes": ("notebooks", "Minutes a cell may run before it's interrupted; 0 for no limit."),
    "kernel_memory_limit_gb": ("notebooks", "Gigabytes a notebook's process may use before it's ended; 0 for no limit."),
    "kernel_max_sessions": ("notebooks", "How many notebooks keep a process of their own."),
    "kernel_idle_minutes": ("notebooks", "Idle minutes before a notebook's process is stopped; 0 keeps it."),
    "allow_notebook_packages": ("packages", "False stops people installing packages into notebook environments."),
    "notebook_package_folder": ("packages", "A folder of approved .whl files that notebook environments install from first."),
    "allow_pypi_packages": ("packages", "False stops notebook environments reaching PyPI for a package the folder doesn't have."),
    "allow_dbconnect_install": ("packages", "False stops the app installing the Databricks Connect client."),
    "dbconnect_index_url": ("packages", "The package index the Databricks Connect client is fetched from, for networks that mirror PyPI."),
    "allow_snowpark_install": ("packages", "False stops the app installing Snowpark Python with local testing for the Snowpark engine on this PC."),
    "snowpark_index_url": ("packages", "The package index Snowpark Python with local testing is fetched from, for networks that mirror PyPI."),
    "sql_page_rows": ("sql", "Rows on each page of a SQL result."),
    "sql_time_limit_minutes": ("sql", "Minutes a SQL query may run before it's stopped; 0 for no limit."),
    "sql_memory_limit_percent": ("sql", "Share of the PC's memory one SQL query may use."),
    "sql_max_concurrent": ("sql", "SQL queries that run at once; more wait in a queue."),
    "sql_temp_dir": ("sql", "Folder for spilled SQL data and result snapshots."),
    "sql_result_retention_hours": ("sql", "Hours a finished query's result is kept; 0 keeps it only until the app closes."),
    "sql_warehouse_writes": ("sql", "False refuses every change to a warehouse, so the Warehouse page only reads."),
    "wh_monitoring_views": ("sql", "False stops the app creating monitoring views in Fabric."),
    "sql_platform_remember": ("sql", "False takes away Don't ask again before a SQL page run on a Databricks or Snowflake warehouse, so every run asks first."),
    "wh_monitoring_auto": ("sql", "Workspace IDs whose warehouses get monitoring views without asking again."),
    "wh_open_in": ("sql", "What opening a warehouse by its name does: the Warehouse page (kratosforge) or Fabric's editor (fabric)."),
    "integrations": ("integrations", "False turns external AI tools off on this PC."),
    "integrations_max_permissions": ("integrations", "The permission categories an external tool may be given."),
    "integrations_http": ("integrations", "False stops the local HTTP API being switched on."),
    "integrations_editors": ("integrations", "False stops editors such as VS Code being paired to run notebooks."),
    "integrations_extensions": ("integrations", "The extensions the person may turn on, by ID."),
    "receipt_redactions": ("integrations", "Parts of a receipt every export leaves out."),
    "appstudio_models": ("appstudio", "False stops App Studio using, adding or testing a model connection."),
    "appstudio_providers": ("appstudio", "The model providers a connection may use, by ID."),
    "appstudio_hosts": ("appstudio", "Exact host names an Azure OpenAI or OpenAI-compatible connection may use."),
    "appstudio_sample_rows": ("appstudio", "False stops any connection sending sample rows."),
    "fabric_full_screen": ("appearance", "Whether the Fabric portal tab fills the window."),
    "find_platforms": ("appearance", "False stops Find (Ctrl+K) from listing Databricks, Snowflake and OneLake tables and items that this PC has already read. Pages, notebooks and commands are still found."),
    "forge_animations": ("appearance", "The first motion switch: false means Professional (motion level 0) unless motion_level is set."),
    "motion_level": ("appearance", "Visual intensity: 0 Professional, 1 Subtle (the default), 2 Heroic, 3 Legendary."),
    "motion_wolf": ("appearance", "Whether the wolf effects show at Heroic and Legendary (motion levels 2 and 3)."),
    "motion_sparks": ("appearance", "Whether spark effects show at Heroic and Legendary (motion levels 2 and 3)."),
    "motion_achievements": ("appearance", "Whether achievement celebrations show at Subtle and above (motion levels 1 to 3)."),
    "motion_ambient": ("appearance", "Whether ambient effects show at Heroic and Legendary (motion levels 2 and 3)."),
    "motion_follow_system": ("appearance", "Whether Windows' reduced-motion setting turns decorative motion off."),
    "ui_explanations": ("appearance", "Whether each page's explanation shows beside it or opens on request."),
    "ui_preview_marks": ("appearance", "How Preview features are marked: tags or dots."),
    "ui_density": ("appearance", "Spacing in tables, lists and toolbars: comfortable or compact."),
    "ui_skin": ("appearance", "The platform skin's ID."),
    "ui_color_mode": ("appearance", "skin follows the skin's own color mode; light or dark overrides it."),
    "learn_mode": ("appearance", "How much learning guidance shows beside work: expert, professional or guided."),
    "learn_mode_sql": ("appearance", "The guidance level for SQL findings only; same follows learn_mode."),
    "learn_mode_notebooks": ("appearance", "The guidance level for notebook findings only; same follows learn_mode."),
    "editor_word_wrap": ("notebooks", "Which code editors wrap long lines: off, notebooks, sql or both."),
    "editor_font_size": ("notebooks", "The code font size in notebook cells and SQL editors, 10 to 24. Each editor keeps its own size when it isn't set (or is 0 in the policy file)."),
    "editor_keys": ("notebooks", "Editing keys in cells and SQL editors: default, or vim (Preview)."),
    "editor_key_overrides": ("notebooks", "A map of editor command to its key, for the commands Settings > Editor lists."),
    "engine_folder": ("signin", "A folder only administrators can change that holds IT's engine, with auto_update false (Preview). Read by the app itself, only from an admin-only policy.json."),
}

# Keys app_settings has no type for (read by integrations/policy.py, appstudio/policy.py and the shell).
_KINDS = {"integrations": "bool", "integrations_http": "bool", "integrations_editors": "bool",
          "integrations_max_permissions": "list", "integrations_extensions": "list", "receipt_redactions": "list",
          "appstudio_models": "bool", "appstudio_sample_rows": "bool", "appstudio_providers": "list",
          "appstudio_hosts": "list", "register_link_scheme": "bool", "fabric_view_sign_in_hosts": "list",
          "engine_download_url": "text"}
# Keys whose value holds objects, not strings, and keys the shell reads only from policy.json: a
# template can't set them, so they stay in the policy file.
_JSON = {"platform", "incident_sla", "editor_key_overrides", "engine_folder"}
# A template's box takes one range, with no gap, so it holds the range app_settings accepts besides 0 for
# these, and the text says 0 comes from leaving it unset (_RANGES). Numbers app_settings only bounds below
# go up to the largest a DWORD holds, which is all Group Policy can write (_HIGH).
DWORD_MAX = 0xFFFFFFFF
_RANGES = {"editor_font_size": s.EDITOR_FONT_SIZES,
           "audit_retention_days": (s.RETENTION_MIN_DAYS, DWORD_MAX),
           "receipt_retention_days": (s.RETENTION_MIN_DAYS, DWORD_MAX)}
_HIGH = {"local_retention_days": DWORD_MAX}


def _kind(key: str) -> tuple[str, dict[str, Any]]:
    if key in _JSON:
        return "json", {}
    if key in s.CHOICES:
        return "enum", {"choices": s.CHOICES[key]}
    if key == "channel":
        return "enum", {"choices": s.CHANNELS}
    t = s.TYPES.get(key)
    if t is None:
        return _KINDS[key], {}
    if t is bool:
        return "bool", {}
    if t is list:
        return "list", {}
    if t is str:
        return "text", {}
    if key in s.SQL_RANGES:
        low, high = s.SQL_RANGES[key]
        return "int", {"low": low, "high": high}
    if key == "motion_level":
        return "int", {"low": s.MOTION_LEVELS[0], "high": s.MOTION_LEVELS[1]}
    if key in _RANGES:
        low, high = _RANGES[key]
        return "int", {"low": low, "high": high}
    return "int", {"low": 0, "high": int(s.LIMITS.get(key, _HIGH.get(key, 0)))}


def settings() -> list[Setting]:
    """One Setting per policy key, in app_settings' order. KeyError for a key with no entry."""
    out = []
    for key in s.POLICY_KEYS:
        category, text = _TEXT[key]
        kind, extra = _kind(key)
        out.append(Setting(key, kind, category, text, user=key in s.USER_KEYS, **extra))
    return out


# ------------------------------------------------------------------ Group Policy templates (ADMX/ADML)

REGISTRY_KEY = r"Software\Policies\KratosBI\KratosForge"
NAMESPACE = "KratosBI.Policies.KratosForge"
REVISION = "1.0"


def _x(text: str) -> str:
    from xml.sax.saxutils import escape
    return escape(text, {'"': "&quot;"})


def _cat(category: str) -> str:
    return f"cat_{category}"


def admx() -> str:
    """The ADMX template: one Machine policy per setting a template can hold (every kind but json),
    writing ``HKLM\\Software\\Policies\\KratosBI\\KratosForge``. A list is a subkey named after the
    setting, one string value per item."""
    out = ['<?xml version="1.0" encoding="utf-8"?>',
           '<!-- Generated by fabric_desktop.policy_schema: python -m fabric_desktop.policy_schema. Don\'t edit by hand. -->',
           (f'<policyDefinitions xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
            f'revision="{REVISION}" schemaVersion="1.0" xmlns="http://schemas.microsoft.com/GroupPolicy/2006/07/PolicyDefinitions">'),
           "  <policyNamespaces>",
           f'    <target prefix="kratosforge" namespace="{NAMESPACE}" />',
           "  </policyNamespaces>",
           f'  <resources minRequiredRevision="{REVISION}" />',
           "  <supportedOn>", "    <definitions>",
           '      <definition name="SUPPORTED_KratosForge" displayName="$(string.SUPPORTED_KratosForge)" />',
           "    </definitions>", "  </supportedOn>",
           "  <categories>",
           '    <category name="KratosForge" displayName="$(string.KratosForge)" />']
    for name in CATEGORIES:
        out += [f'    <category name="{_cat(name)}" displayName="$(string.{_cat(name)})">',
                '      <parentCategory ref="KratosForge" />', "    </category>"]
    out += ["  </categories>", "  <policies>"]
    for st in settings():
        if st.kind == "json":
            continue
        head = (f'    <policy name="{st.key}" class="Machine" displayName="$(string.{st.key})" '
                f'explainText="$(string.{st.key}_Help)" key="{REGISTRY_KEY}"')
        body = [f'      <parentCategory ref="{_cat(st.category)}" />',
                '      <supportedOn ref="SUPPORTED_KratosForge" />']
        if st.kind == "bool":
            out.append(head + f' valueName="{st.key}">')
            out += body + ['      <enabledValue><decimal value="1" /></enabledValue>',
                           '      <disabledValue><decimal value="0" /></disabledValue>']
        else:
            out.append(head + f' presentation="$(presentation.{st.key})">')
            out += body + ["      <elements>"]
            if st.kind == "enum":
                out.append(f'        <enum id="{st.key}" valueName="{st.key}" required="true">')
                for c in st.choices:
                    out.append(f'          <item displayName="$(string.{st.key}_{c})"><value><string>{_x(c)}</string></value></item>')
                out.append("        </enum>")
            elif st.kind == "int":
                out.append(f'        <decimal id="{st.key}" valueName="{st.key}" required="true" '
                           f'minValue="{st.low}" maxValue="{st.high}" />')
            elif st.kind == "text":
                out.append(f'        <text id="{st.key}" valueName="{st.key}" required="true" maxLength="2048" />')
            elif st.kind == "list":
                out.append(f'        <list id="{st.key}" key="{REGISTRY_KEY}\\{st.key}" valuePrefix="" />')
            out.append("      </elements>")
        out.append("    </policy>")
    out += ["  </policies>", "</policyDefinitions>", ""]
    return "\n".join(out)


# Said on every policy: where else the setting can be set, and which wins.
# What Group Policy and Intune show as each setting's name: written for the person managing it, not
# derived from the key ("Motion wolf" said nothing). tests/test_policy_schema.py needs one per key.
_TITLES: dict[str, str] = {
    "client_id": "Sign in with your own app registration (client ID)",
    "channel": "Update channel",
    "show_preview": "Show features in preview",
    "support_url": "Where \"Report a problem\" sends reports",
    "kernel_process": "Run each notebook in its own process",
    "auto_update": "Let the app update itself",
    "allow_fabric_runs": "Allow runs on Fabric capacity",
    "allow_replay_samples": "Allow data samples in replay bundles",
    "allowed_tenants": "Tenants people may sign in to",
    "allowed_tenants_fail_closed": "Refuse sign-in while the tenant list can't be read",
    "allow_tenant_admin_writes": "Allow organization-wide changes in Fabric",
    "allowed_run_workspaces": "Workspaces Fabric runs may start in",
    "allowed_capacities": "Capacities Fabric runs may use",
    "keep_in_fabric_workspaces": "Workspaces whose data stays in Fabric (Preview)",
    "find_platforms": "Let Find list platform tables and items",
    "local_retention_days": "Days to keep unused local copies of lakehouse data",
    "telemetry": "Send usage data",
    "audit_retention_days": "Days to keep audit trails",
    "receipt_retention_days": "Days to keep run receipts",
    "telemetry_connection_string": "Send usage data to your own Application Insights",
    "cell_time_limit_minutes": "Notebook cell time limit (minutes)",
    "kernel_memory_limit_gb": "Notebook process memory limit (GB)",
    "kernel_max_sessions": "Most notebooks that keep their own process",
    "kernel_idle_minutes": "Stop idle notebook processes after (minutes)",
    "allow_optimize_lakehouse": "Allow a shared optimization lakehouse",
    "allow_notebook_packages": "Allow installing notebook packages",
    "forge_animations": "Show forge animations",
    "allow_staging_cleanup": "Allow deleting leftover staging lakehouses",
    "allow_central_environment": "Allow a shared KratosForge Environment in Fabric",
    "sql_page_rows": "Rows per page of SQL results",
    "sql_time_limit_minutes": "SQL query time limit (minutes)",
    "sql_memory_limit_percent": "Memory one SQL query may use (percent)",
    "sql_max_concurrent": "Most SQL queries that run at once",
    "sql_temp_dir": "Folder for SQL spill and results",
    "sql_result_retention_hours": "Hours to keep finished SQL results",
    "sql_warehouse_writes": "Allow changes to warehouses",
    "wh_monitoring_views": "Allow warehouse monitoring views",
    "wh_monitoring_auto": "Workspaces that get monitoring views without asking",
    "sql_platform_remember": "Allow \"Don't ask again\" before Databricks or Snowflake runs",
    "allow_lineage_send": "Allow sending run lineage to a catalog",
    "lineage_hosts": "Catalog hosts that receive run lineage",
    "motion_level": "Visual intensity (motion level)",
    "motion_wolf": "Show wolf effects",
    "motion_sparks": "Show spark effects",
    "motion_achievements": "Show achievement celebrations",
    "motion_ambient": "Show ambient effects",
    "motion_follow_system": "Follow Windows' Animation effects setting",
    "sign_in_tenant": "Organization to sign in to (guests)",
    "allow_signed_out_schedules": "Allow schedules to run while signed out of Windows",
    "platform_presence": "Record owners' last-used dates in the platform catalog",
    "onelake_writes": "How notebooks write tables to OneLake",
    "onelake_compression": "Compression for tables written to OneLake",
    "onelake_skip_unchanged": "Skip uploading unchanged tables",
    "wh_open_in": "Where a warehouse opens",
    "fabric_full_screen": "Open the Fabric portal full screen",
    "ui_explanations": "Where page explanations show",
    "ui_preview_marks": "How preview features are marked",
    "ui_density": "Spacing in tables and lists",
    "ui_skin": "Platform skin",
    "ui_color_mode": "Light or dark mode",
    "editor_word_wrap": "Wrap long lines in code editors",
    "editor_font_size": "Code font size",
    "editor_keys": "Editing keys (default or Vim)",
    "learn_mode": "Learning guidance level",
    "learn_mode_sql": "Learning guidance level for SQL",
    "learn_mode_notebooks": "Learning guidance level for notebooks",
    "notebook_package_folder": "Folder of approved notebook packages",
    "allow_pypi_packages": "Allow notebook packages from PyPI",
    "allow_dbconnect_install": "Allow installing Databricks Connect",
    "dbconnect_index_url": "Package index for Databricks Connect",
    "allow_snowpark_install": "Allow installing Snowpark",
    "snowpark_index_url": "Package index for Snowpark",
    "integrations": "Allow external AI tools",
    "integrations_max_permissions": "Most permissions an external AI tool may get",
    "integrations_http": "Allow the local HTTP API",
    "integrations_extensions": "Extensions people may turn on",
    "integrations_editors": "Allow VS Code and other editors to run notebooks",
    "receipt_redactions": "Parts every receipt export leaves out",
    "appstudio_models": "Allow AI model connections in App Studio",
    "appstudio_providers": "Model providers App Studio may use",
    "appstudio_hosts": "Hosts App Studio model connections may use",
    "appstudio_sample_rows": "Allow App Studio to send sample rows",
    "fabric_view_sign_in_hosts": "Your identity provider's sign-in hosts",
    "register_link_scheme": "Register kratosforge:// links",
    "engine_download_url": "Download the engine from your own server",
    "platform": "Platform workspaces",
    "incident_sla": "Incident response targets",
    "editor_key_overrides": "Editor key bindings",
    "engine_folder": "Engine folder that only administrators can change",
}

_PRECEDENCE = " Set here, it wins over the same key in %ProgramData%\\FabricDesktop\\policy.json."


def adml() -> str:
    """The en-US ADML: each policy's name and help, and the box it shows."""
    strings = [("KratosForge", "KratosForge"), ("SUPPORTED_KratosForge", "KratosForge builds that read Group Policy (see its release notes)")]
    strings += [(_cat(k), v) for k, v in CATEGORIES.items()]
    presentations = []
    for st in settings():
        if st.kind == "json":
            continue
        help_text = st.text + (" People can change it in Settings unless this policy sets it." if st.user else "")
        if st.kind == "list":
            help_text += " Add one item per line."
        help_text += f" Policy file key: {st.key}."
        help_text += _PRECEDENCE
        strings += [(st.key, _TITLES.get(st.key) or st.key.replace("_", " ").capitalize()), (f"{st.key}_Help", help_text)]
        strings += [(f"{st.key}_{c}", c) for c in st.choices]
        if st.kind == "enum":
            presentations.append(f'      <presentation id="{st.key}"><dropdownList refId="{st.key}" noSort="true">'
                                 f"{_x(st.key)}</dropdownList></presentation>")
        elif st.kind == "int":
            presentations.append(f'      <presentation id="{st.key}"><decimalTextBox refId="{st.key}" '
                                 f'defaultValue="{st.low}">{_x(st.key)}</decimalTextBox></presentation>')
        elif st.kind == "text":
            presentations.append(f'      <presentation id="{st.key}"><textBox refId="{st.key}"><label>{_x(st.key)}</label>'
                                 "</textBox></presentation>")
        elif st.kind == "list":
            presentations.append(f'      <presentation id="{st.key}"><listBox refId="{st.key}">{_x(st.key)}</listBox></presentation>')
    out = ['<?xml version="1.0" encoding="utf-8"?>',
           '<!-- Generated by fabric_desktop.policy_schema: python -m fabric_desktop.policy_schema. Don\'t edit by hand. -->',
           (f'<policyDefinitionResources xmlns:xsd="http://www.w3.org/2001/XMLSchema" '
            f'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" revision="{REVISION}" schemaVersion="1.0" '
            'xmlns="http://schemas.microsoft.com/GroupPolicy/2006/07/PolicyDefinitions">'),
           "  <displayName>KratosForge</displayName>",
           "  <description>KratosForge policy settings</description>",
           "  <resources>", "    <stringTable>"]
    out += [f'      <string id="{i}">{_x(t)}</string>' for i, t in strings]
    out += ["    </stringTable>", "    <presentationTable>", *presentations, "    </presentationTable>",
            "  </resources>", "</policyDefinitionResources>", ""]
    return "\n".join(out)


TEMPLATE_DIR = ("deploy", "policy")


def write_templates(repo: Any) -> None:
    """Writes deploy/policy/KratosForge.admx and en-US/KratosForge.adml under ``repo``."""
    from pathlib import Path
    folder = Path(repo).joinpath(*TEMPLATE_DIR)
    (folder / "en-US").mkdir(parents=True, exist_ok=True)
    (folder / "KratosForge.admx").write_bytes(admx().encode("utf-8"))
    (folder / "en-US" / "KratosForge.adml").write_bytes(adml().encode("utf-8"))


if __name__ == "__main__":
    import sys
    from pathlib import Path
    write_templates(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[2])
