# Configure Azure and Fabric

KratosForge needs no app registration: it signs people in as themselves through Microsoft's own Fabric sign-in, the same one Fabric CLI uses. What's left to set up is a few Fabric settings, and workspaces with capacity. This page walks through it in order. It is written for whoever administers Fabric in your organization. Most of it is done once.

Everything about sign-in and permissions, including how to use your own app registration if your organization requires one, is in **[permissions.md](permissions.md)**.

| Step | Who does it | Once or per person |
| --- | --- | --- |
| [1. Check your Fabric tenant settings](#1-check-your-fabric-tenant-settings) | Fabric administrator | Once |
| [2. Check sign-in policies](#2-check-sign-in-policies) | Entra or Conditional Access administrator | Once |
| [3. Only if required: your own app registration](#3-only-if-required-your-own-app-registration) | Entra Application Administrator | Once, and usually not at all |
| [4. Push settings to everyone](#4-push-settings-to-everyone) | IT | Once, optional |
| [5. Plan workspaces and capacity](#5-plan-workspaces-and-capacity) | Fabric or workspace admins | Once per project |
| [6. Give people access](#6-give-people-access) | Workspace admins | Per person or group |
| [7. Optional extras](#7-optional-extras) | Varies | As needed |
| [8. Check it works](#8-check-it-works) | One user | Once |

## 1. Check your Fabric tenant settings

In the **Fabric admin portal** (`app.fabric.microsoft.com` > gear > **Admin portal > Tenant settings**), check these. Most tenants already have them on.

| Setting | Where | Needed for |
| --- | --- | --- |
| **Users can access data stored in OneLake with apps external to Fabric** | OneLake settings | Everything that reads or writes tables and files. KratosForge talks to OneLake from outside Fabric, so if this is off every read and write is refused. |
| **Users can create Fabric items** | Microsoft Fabric | Creating lakehouses, notebooks, variable libraries and semantic models. |
| **Create workspaces** | Workspace settings | Only if people will create Dev, Test or Prod workspaces from the app. |
| **Service principals can use Fabric APIs** | Developer settings | Only for the [headless agent](agent.md). Enable it for a security group that contains the agent's identity. |

Settings can be on for the whole organization or for named security groups. If you limit them to groups, make sure KratosForge's users are in them.

## 2. Check sign-in policies

There is no app to register and no consent to grant. People sign in with their work account; on Windows that usually happens through Windows itself, with no prompt.

Two Conditional Access policies can still get in the way:

- **"Require a compliant or managed device"**: works on PCs your organization manages, because Windows sign-in proves the device. Unmanaged PCs are refused, as they are for Fabric in the browser.
- **Policies that block Microsoft's developer tools** (Azure CLI, Fabric CLI) for some users: KratosForge signs in through the Fabric CLI app, so those users are refused too. Exclude the Fabric CLI app for KratosForge's users, or use step 3.

[permissions.md](permissions.md#microsofts-fabric-sign-in-what-it-may-need-to-check) has the details and which features each Microsoft API covers.

## 3. Only if required: your own app registration

Skip this unless your organization requires every app to use a registration in your own tenant, or wants to pick the exact permissions. Then follow [permissions.md: Using your own app registration](permissions.md#using-your-own-app-registration): register a public client with the redirect URI `http://localhost`, add the delegated permissions in its table, and give its ID to everyone with step 4. None of those permissions needs admin consent, unless your tenant stops users consenting to apps.

## 4. Push settings to everyone

Nothing here is required. A policy file at `%ProgramData%\FabricDesktop\policy.json`, pushed with Intune or Group Policy, can fix the update channel or turn self-updates off, hide Preview features, keep work off Fabric capacity, limit sign-in to your own tenant, point **Report a problem** at your own support channel, and name your own app registration (step 3). People see "Set by your organization" and can't change those settings.

Group Policy and Intune can set the same keys, except the structured ones (`platform`, `incident_sla`, `editor_key_overrides`) and `engine_folder`, through the ADMX templates in `deploy/policy`. A value set there wins over the same key in the file ([Enterprise install](enterprise-install.md#deploy)).

A policy file that sets everything an organization usually wants:

```json
{
  "channel": "stable",
  "show_preview": false,
  "support_url": "https://teams.microsoft.com/l/channel/..."
}
```

| Key | Values | Effect |
| --- | --- | --- |
| `allow_fabric_runs` | `true` (default) or `false` | `false` keeps work off Fabric capacity: Run in Fabric, Fabric schedules, Optimize and the Fabric side of a proof are refused with a message, and turning a Fabric schedule off still works. Runs on the PC are not affected |
| `allowed_run_workspaces` | A list of workspace IDs | The app starts Fabric jobs, Fabric schedules, Optimize and Spark sessions only in these workspaces. Any other is refused with a message before anything is sent. Leave it out to allow any |
| `allowed_capacities` | A list of capacity IDs | Those runs start only when the workspace is on one of these capacities. The app reads the workspace's capacity first, and a run whose capacity it can't read is refused. Leave it out to allow any |
| `allow_tenant_admin_writes` | `true` (default) or `false` | `false` stops the app making changes for the whole organization with Fabric's admin API: creating a domain in Fabric from Data mesh (Tenant.ReadWrite.All) is refused with a message. Reading domains and tenant settings still works |
| `allow_central_environment` | `true` (default) or `false` | `false` stops the app creating, adopting, connecting to or checking a KratosForge Environment |
| `allow_optimize_lakehouse` | `true` (default) or `false` | `false` stops the app creating, connecting to or writing to shared optimization lakehouses ([Optimize](optimize/README.md)) |
| `allow_staging_cleanup` | `true` (default) or `false` | `false` stops the Estate X-ray deleting leftover Dataflow Gen2 staging lakehouses; it still lists them ([X-ray fixes](xray-fixes.md#leftover-staging-lakehouses)) |
| `allow_signed_out_schedules` | `true` (default) or `false` | `false` stops schedules on this PC running while the person is signed out of Windows: none can be set that way, and ones already set are paused when the app starts and skip any run Windows still starts (Monitor says why). Windows keeps the person's password with such a task until it is switched back to run while signed in or removed ([Notebooks](notebooks.md)) |
| `allow_notebook_packages` | `true` (default) or `false` | `false` stops people installing Python packages into notebook environments ([notebooks](notebooks.md#notebook-environments-preview)); notebooks use the app's packages only |
| `notebook_package_folder` | A full path to a folder of approved `.whl` files, such as `"D:\\wheels"` or `"\\\\fileserver\\python-wheels"` (Preview) | Notebook environments install from this folder first, without reaching any package index. A package that isn't there goes to PyPI only if `allow_pypi_packages` allows it. On that PyPI try, every package the folder has stays at the folder's version, so a public package with the same name can't replace an approved one. A web address or a relative path is refused. If the folder can't be reached, the install stops and doesn't go to PyPI instead |
| `allow_pypi_packages` | `true` (default) or `false` (Preview) | `false` stops notebook environments installing from PyPI, or from the index this PC's pip is set up for. With `notebook_package_folder` set, packages then come only from that folder. With no folder, nothing can be installed |
| `allow_replay_samples` | `true` (default) or `false` | `false` takes "A sample of the input data" out of the Save replay bundle dialog, so a replay bundle never holds lakehouse rows. Code, input versions and the error with secrets removed are still saved |
| `allow_lineage_send` | `true` (default) or `false` (Preview) | `false` stops the app and agents on the PC sending run lineage to a catalog address a project sets ([Send lineage to a catalog](metadata-guide.md#send-lineage-to-a-catalog-preview)). Exporting lineage to a file still works |
| `lineage_hosts` | A list of host names, like `["lineage.contoso.com"]` (Preview) | Catalog hosts the app on this PC sends run lineage to without asking. Set here, the list is fixed: people can't allow another host, and an agent on the PC sends only to a host that is on this list and on `agent.lineage_hosts` in its `agent.toml`. While Group Policy's list can't be read, an agent sends no lineage and says why |
| `allowed_tenants` | A list of tenant (directory) IDs | People can only sign in with accounts from these tenants. Any other account is signed out again with a message. Leave it out to allow any |
| `keep_in_fabric_workspaces` | A list of workspace IDs, or `["*"]` (Preview) | KratosForge never reads these workspaces' data onto the PC, and work there runs in Fabric. A guardrail, not a boundary ([Keep workspaces in Fabric](security.md#keep-workspaces-in-fabric-preview)). A list that can't be read, or holds anything but workspace IDs and `"*"`, keeps every workspace in Fabric |
| `allowed_tenants_fail_closed` | `true` or `false` (default) | `true` refuses sign-in while the tenant list can't be read: the policy file can't be read and the PC has no copy of one it read before, or the Group Policy key or its `allowed_tenants` subkey can't be read. The account isn't signed out, and sign-in works again as soon as the list can be read. Off, people can still sign in then, with any account. This setting only applies where it can itself be read, so set it in both the policy file and Group Policy if you use both |
| `sign_in_tenant` | A tenant (directory) ID, or a domain like `northwind.com` | The organization sign-in goes to, for people who work in your tenant as guests (B2B). It widens where sign-in goes, so it applies only from a policy file or Group Policy key only administrators could have written; from any other it is ignored and listed under **Settings > Help and about**, and each person's own choice (Settings > Account > Switch organization, Preview) stands. Applied, sign-in goes to that organization and Settings says IT chose it. `allowed_tenants` still applies |
| `auto_update` | `true` (default) or `false` | `false` stops the app updating itself, so you roll out builds yourself ([Enterprise install](enterprise-install.md)) |
| `cell_time_limit_minutes` | `0` to `10080` (default `0`, for none) | With `kernel_process`: minutes a notebook cell may run before it's interrupted (none by default) |
| `channel` | `stable` (default) or `preview` | Fixes the update channel. Group Policy can set it too, and its value wins |
| `client_id` | Your own app's Application (client) ID | Only with step 3. Leave it out to keep Microsoft's sign-in |
| `register_link_scheme` | `true` (default) or `false` | `false` stops the app registering `kratosforge://` links for the Windows user, and removes a registration it made earlier, so links from VS Code, a terminal or a browser don't open the app ([Links into KratosForge](vscode.md#links-into-kratosforge)). The app then also opens no link listener on `127.0.0.1`, and a link given on its command line is refused. Read by the app itself at start |
| `engine_download_url` | An `https://` folder address, such as `"https://files.contoso.com/kratosforge/build-0123456789ab"` | Only with `"auto_update": false`. The app downloads its engine from this folder instead of GitHub, for networks that can't reach GitHub. Put the files of the build's `build-<commit>` release there unchanged: `fabric-desktop-engine.zip`, `version.json` and `fabric-desktop-engine-update.zip`. The app still installs only an engine whose `version.json` names its own build and whose zip matches the checksum there. No user name, `?`, `#`, `%`, backslash or space in the address, so the folder must be readable without signing in, for example on an internal web server. Read by the app itself ([Enterprise install](enterprise-install.md#host-the-engine-yourself)) |
| `engine_folder` | A full local folder path, such as `"C:\\Program Files\\KratosForge\\engine"` | Preview. Only with `"auto_update": false`. The app runs its engine from `<folder>\<build commit>\python.exe`, which IT installs, instead of the user's own folder, so AppLocker and App Control for Business can allow it by path. Used only when the policy file, the folder and the build's folder can be changed by nobody but SYSTEM, Administrators or TrustedInstaller; otherwise the engine doesn't start and the app says why. Read by the app itself ([Enterprise install](enterprise-install.md#keep-the-engine-in-a-folder-only-administrators-can-write-preview)) |
| `fabric_view_sign_in_hosts` | A list of exact host names, for example `["adfs.contoso.com", "contoso.okta.com"]` | Only if your tenant's sign-in hands off to your own identity provider (AD FS, Okta, Ping and similar). The Fabric view (Monitor and Fabric pages) opens only Fabric and Microsoft sign-in pages and sends every other page to the default browser, so without this key people can't sign in inside it. Hosts here are treated like Microsoft's sign-in hosts: `https` only, default port, no user name in the link. Each entry must be a whole host name: no `*`, `https://`, port or path. Entries that aren't are skipped and listed in **Settings > Help and about**. Read by the app itself when the view opens; a missing or unreadable file adds no hosts ([Security](security.md#threats-and-what-stops-them)) |
| `motion_level` | `0` to `3` (default `1`) | Experience mode: 0 Professional, 1 Subtle, 2 Heroic, 3 Legendary ([Living Experience](forge-animations.md)). Progress and results show the same at every level |
| `ui_explanations` | `"on_request"` or `"beside"` (default `"on_request"`) | Where each page's How this works panel and one-line explanation show: from the title bar's info button, or on the page ([Layout](user-guide.md#layout)) |
| `ui_preview_marks` | `"tags"` or `"dots"` (default `"tags"`) | How Preview features were marked. Nothing is in Preview since 2026-12-28, so Settings no longer shows it and it changes nothing |
| `ui_density` | `"comfortable"` or `"compact"` (default `"comfortable"`) | Spacing in tables, lists and toolbars |
| `ui_skin` | a skin id (default `"kratosforge"`) | Which [platform skin](skins.md) the app uses. Appearance and page arrangement only: it never changes engines, connections or projects |
| `ui_color_mode` | `"skin"`, `"light"` or `"dark"` (default `"skin"`) | Light or dark for everyone. `"skin"` follows the skin's own mode, which is light for KratosForge. Set here, it applies even with Preview features hidden, and Settings shows it locked |
| `motion_wolf`, `motion_sparks`, `motion_ambient` | `true` (default) or `false` | `false` turns that family of effects off |
| `motion_achievements` | `true` (default) or `false` | `false` turns off achievement celebrations from the developer profile |
| `motion_follow_system` | `true` (default) or `false` | `true`: Windows' reduced-motion setting turns motion off whatever the level. People can untick it to keep motion under reduced motion; set it to `true` here to stop that |
| `forge_animations` | `true` (default) or `false` | Kept from the first version: `false` locks `motion_level` at 0 unless the policy file also sets `motion_level` |
| `incident_sla` | Minutes per priority: `{"P1": {"acknowledge_minutes": 15, "resolve_minutes": 240}, ...}`, `0` for no target | Your own targets for acknowledging and resolving incidents; priorities left out keep the defaults ([Incidents](incidents.md#slas)) |
| `kernel_memory_limit_gb` | `0` to `1024` (default `0`, for none) | With `kernel_process`: gigabytes a notebook's process may use before it's ended (none by default). A new process already uses about 0.8 GB on Windows, so set 2 or more |
| `kernel_process` | `true` (default) or `false` | Runs notebook cells in a Python process of their own, so Stop and crashes end only that process (on by default; `false` runs cells inside the app's engine) |
| `kernel_max_sessions` | 0 to 20 (default `5`; `0` means 5) | With `kernel_process`: notebooks that keep a process of their own. Opening one more stops the least recently used idle one and clears its variables; a running notebook is never stopped |
| `kernel_idle_minutes` | 0 to 10080 (default `0`, which keeps them) | With `kernel_process`: minutes a notebook's process may sit idle before it's stopped |
| `editor_word_wrap` | `"off"` (default), `"notebooks"`, `"sql"` or `"both"` | Which code editors wrap long lines instead of scrolling sideways ([Editor settings](user-guide.md#editor-settings)) |
| `editor_font_size` | `0` (default) or `10` to `24` | The code font size in px in notebook cells and SQL editors. `0` keeps each editor's own size |
| `editor_keys` | `"default"` (default) or `"vim"` | Vim's modal editing in notebook cells and SQL editors. `"vim"` applies only while Preview features are shown |
| `editor_key_overrides` | A map of editor command to key, for example `{"format": "Mod-Shift-i"}` | Changed keys for the commands Settings > Editor > Change keys lists. Usually left to each person |
| `learn_mode` | `"expert"`, `"professional"` (default) or `"guided"` | How much learning guidance shows beside people's work: findings only, a line on why with explanations on request, or explanations open with the lesson that covers a finding and a suggested next lesson ([Learn](learn.md#guidance), Preview). `"focus"` and `"learning"`, the first names, still read as `"expert"` and `"guided"`. Checks and policy-required rules are the same at every level |
| `learn_mode_sql`, `learn_mode_notebooks` | `"same"` (default), `"expert"`, `"professional"` or `"guided"` | The guidance level for SQL or for notebooks only. `"same"` follows `learn_mode` |
| `local_retention_days` | A whole number of days (default `30`; `0` keeps them) | Local copies of lakehouse data that haven't been used for this long are deleted when the app starts, and then daily while it stays open: files notebooks read, the metadata framework's download cache, the table and column names kept for SQL completion, and the app's copies of replay bundles (which can hold a sample of table data). File previews don't wait for this: each is deleted once read, and one left by an engine that stopped mid-preview goes at the next start, even with `0`. Notebooks, settings and history are never deleted. A headless agent does the same in its home, at start and then daily |
| `audit_retention_days` | `0` (default) or a whole number of days, at least `30` | How long the audit trails on this PC are kept: the app's, external AI tools' and a headless agent's. With a limit, each month whose end is older than this is deleted whole when the app or a headless agent starts, and then daily while it runs. The newest month is never deleted. Each cleanup first adds an `audit_pruned` line, and nothing is deleted if that line can't be written. `fabric-desktop audit --verify` still checks the rest of the trail and says where it now starts. With `0`, nothing is deleted. Ship the files to a log store first if you must keep them longer |
| `receipt_retention_days` | `0` (default) or a whole number of days, at least `30` | How long run receipts (`receipts\`) are kept. With a limit, receipts older than this are deleted when the app starts and then daily while it runs, after a `receipts_pruned` audit line. With `0`, nothing is deleted |
| `onelake_compression` | `"zstd"` or `"snappy"` (default `"zstd"`) | How table files written from this PC are compressed. Zstandard files are about a quarter smaller, so they upload sooner ([Writing to OneLake](architecture.md#writing-to-onelake)) |
| `onelake_skip_unchanged` | `true` or `false` (default `true`) | An overwrite of exactly the rows a table already holds from KratosForge uploads nothing |
| `onelake_writes` | `"local_first"` or `"direct"` (default `"local_first"`) | The default for notebooks that don't choose: write on this PC and upload in the background, or straight to OneLake. Each notebook can still choose its own unless the policy fixes this |
| `show_preview` | `true` (default) or `false` | Shows or hides every feature tagged Preview |
| `sql_max_concurrent` | 1 to 8 (default `2`) | SQL page queries that run at once; more wait in a queue ([SQL execution](sql-execution.md#limits)) |
| `sql_memory_limit_percent` | 10 to 90 (default `60`) | Share of the PC's memory one SQL page query may use; more spills to the temp folder |
| `sql_page_rows` | 100 to 10000 (default `1000`) | Rows per page of SQL page results |
| `sql_result_retention_hours` | 0 to 168 (default `24`; `0` keeps them until the app closes) | How long a finished SQL page query's result is kept for paging and export |
| `sql_warehouse_writes` | `true` or `false` (default `true`) | Whether the Warehouse page may change a warehouse (DDL, DML, EXEC). Each change still shows what it changes and asks first; `false` makes every warehouse read-only in the app |
| `platform_presence` | `true` or `false` (default `false`) | Whether the app records the date each person last used the platform in its catalog, where everyone with access to the catalog can read it. Owner coverage uses it to name owners who have gone quiet. Personal data: see [Security](security.md#personal-data-in-the-platforms-catalog) |
| `platform` | `{"prod": {"workspace_id": "...", "functions_id": "..."}, ...}` | The Platform workspace each environment uses, so nobody has to choose **Join existing** ([Platform](platform.md)). Taken only from a file only administrators could have written ([Enterprise install](enterprise-install.md#deploy)) |
| `wh_monitoring_views` | `true` or `false` (default `true`) | Whether a warehouse's Monitoring tab may build monitoring views (KQL querysets) in Fabric, after a confirm. `false` stops building for everyone; the tab still reads monitoring ([Warehouse: Monitoring](warehouse.md#monitoring-preview)) |
| `sql_platform_remember` | `true` or `false` (default `true`) | Whether the SQL page's confirm before a run on a Databricks SQL warehouse or a Snowflake warehouse offers Don't ask again. `false` makes every run there ask first ([SQL on Databricks and Snowflake](sql-execution.md#runs-on-a-databricks-or-snowflake-warehouse-preview)) |
| `wh_monitoring_auto` | A list of workspace ids | Workspaces where a warehouse's Monitoring tab builds the monitoring views without asking. Set here, the list is fixed: people can't add or remove a workspace |
| `wh_open_in` | `"kratosforge"` or `"fabric"` (default `"kratosforge"`) | What clicking a warehouse's or SQL analytics endpoint's name opens: the app's Warehouse page or Fabric's own editor in the Fabric portal tab. **Open in Fabric** stays on every row ([Warehouse page](warehouse.md#the-warehouse-page)) |
| `fabric_full_screen` | `true` or `false` (default `false`) | Whether **Workspaces > Fabric portal** opens filling the window; its **Full screen** button sets it ([Fabric](user-guide.md#fabric)) |
| `find_platforms` | `true` or `false` (default `true`) | Whether **Find** (Ctrl+K) also lists Databricks, Snowflake and OneLake tables and items that this PC has already read. `false` turns that off; pages, notebooks and commands are still found. It does nothing while `show_preview` is `false` |
| `sql_temp_dir` | A full folder path (default: the app's data folder) | Where SQL page queries spill data and keep results |
| `sql_time_limit_minutes` | 0 to 1440 (default `10`; `0` for no limit) | Minutes an SQL page query may run before it's stopped |
| `support_url` | An `https://` link or a `mailto:` address | Where **Report a problem** sends people, instead of GitHub |
| `telemetry` | `true` or `false` (default `false`) | Usage data on, or off, for everyone; people can't change it ([Usage data](telemetry.md#for-it-admins)) |
| `telemetry_connection_string` | An Application Insights connection string, `InstrumentationKey=...;IngestionEndpoint=https://...` | Sends usage data to your own Application Insights resource instead of KratosBI's. One that isn't a connection string sends nothing |
| `allow_dbconnect_install` | `true` (default) or `false` | `false` stops the app installing the Databricks Connect client for a cluster's runtime. The app installs only the exact packages its own lock files pin, each checked against its hash ([Engines](engines.md#databricks-connect-preview)) |
| `dbconnect_index_url` | An `https://` package index address, such as `"https://pkgs.contoso.com/pypi/simple"` | Where the app fetches the Databricks Connect client from, instead of the public Python package index, for networks that mirror it. No user name or password in the address. The hashes in the lock files still apply, so the mirror must serve the same files |
| `allow_snowpark_install` | `true` (default) or `false` | `false` stops the app installing Snowpark Python with local testing for the Snowpark engine on this PC. The app installs only the exact packages its own lock file pins, each checked against its hash ([Engines](engines.md#snowpark-on-this-pc-preview)) |
| `snowpark_index_url` | An `https://` package index address, such as `"https://pkgs.contoso.com/pypi/simple"` | Where the app fetches Snowpark Python from, instead of the public Python package index, for networks that mirror it. No user name or password in the address. The hashes in the lock file still apply |
| `integrations` | `false` | Turns off external AI tools (MCP and the local API) on the PC; see [permissions.md: External AI tools](permissions.md#external-ai-tools) |
| `integrations_http` | `false` | Stops anyone switching on the local HTTP API; MCP over stdio still works if integrations are on |
| `integrations_editors` | `false` | Stops anyone letting VS Code windows run notebooks on this PC ([Run cells from VS Code](vscode.md#run-cells-from-vs-code)); existing pairings stop working |
| `integrations_max_permissions` | A list of categories, for example `["READ_METADATA", "READ_DATA"]`, or `[]` for none | The most an external AI tool can be given. The categories are `READ_METADATA`, `READ_DATA`, `WRITE_LOCAL_FILES`, `EXECUTE_LOCAL_CODE`, `WRITE_ONELAKE`, `MODIFY_FABRIC_ARTIFACTS`, `DEPLOY_TO_FABRIC` and `MANAGE_CONNECTIONS` ([External AI tools](permissions.md#external-ai-tools)). Leave it out to allow every category the app offers |
| `integrations_extensions` | A list of extension ids, for example `["notebook-outline"]`; `[]` for none | Which extensions people can turn on in Settings > Integrations |
| `receipt_redactions` | A list of receipt parts: `identity`, `locations`, `values`, `machine` | Parts every receipt export leaves out: who ran it, workspace and lakehouse names and ids, example row values, and this PC's name and hardware. External AI tools' exports follow it too |
| `appstudio_models` | `false` | Turns off AI model connections in [App Studio](app-studio.md): none can be added, tested or used. Projects, Design and the local preview still work |
| `appstudio_providers` | A list of provider ids, for example `["azure-openai", "ollama"]`; `[]` for none | Which model providers App Studio connections may use: `anthropic`, `openai`, `azure-openai`, `gemini`, `ollama`, `openai-compatible` |
| `appstudio_hosts` | A list of exact host names, for example `["contoso.openai.azure.com"]`; `[]` for none | The addresses an Azure OpenAI or OpenAI-compatible connection may reach. Hosted providers only use their own address and Ollama only this PC, so this doesn't apply to them |
| `appstudio_sample_rows` | `false` | No App Studio connection may send sample rows to a model, whatever its consent says: schema and metadata only |

A key that is misspelled is ignored. An invalid file or key fails closed for anything the file can restrict, so a mistake never opens up what you meant to lock down:

- **The file is there but can't be read** (a stray comma, not one JSON object, no permission to open it): each PC keeps using the last copy of the file it could read, as Group Policy keeps its last applied settings, until you fix it. Each PC saves that copy whenever it reads a valid file, and deletes it when the file is removed. The copy is `%LOCALAPPDATA%\FabricDesktop\policy-last-good.json`. It sits in the person's own profile, so someone could edit it, but it only counts while the real file is broken, and **Settings > Help and about** says when it is in use.
- **The file can't be read and the PC has never read a valid one** (a new PC whose first file is broken): none of it applies, and every restriction takes its most restrictive value until you fix it. People can still sign in and work on their PC (unless `allowed_tenants_fail_closed` is set in Group Policy), but there are no runs in Fabric, no workspace's data is read onto the PC (every workspace is kept in Fabric), no warehouse changes or monitoring views, Preview features and telemetry are off, the app installs no Databricks Connect client or Snowpark runtime, notebooks can't install packages, the app doesn't create, connect to or check a KratosForge Environment, replay bundles hold no data samples, schedules on the PC don't run while the person is signed out of Windows, the Estate X-ray deletes no staging lakehouses, no domain is created in Fabric, the owner coverage dates aren't recorded, external AI tools are off with no permissions, no HTTP API, no VS Code pairing and no extensions, App Studio has no model connections, and receipt exports leave out every part. Other settings (`client_id`, `channel`, `support_url`, `platform`, the SQL and notebook limits, `local_retention_days`) go back to what they'd be with no file.
- **A restriction has the wrong kind of value** (`"false"` in quotes instead of `false`): that key takes its most restrictive value. `allow_fabric_runs`, `show_preview`, `telemetry`, `sql_warehouse_writes`, `wh_monitoring_views`, `sql_platform_remember`, `allow_dbconnect_install`, `allow_snowpark_install`, `allow_notebook_packages`, `allow_pypi_packages`, `allow_optimize_lakehouse`, `allow_central_environment`, `allow_replay_samples`, `allow_lineage_send`, `allow_signed_out_schedules`, `allow_staging_cleanup`, `allow_tenant_admin_writes`, `platform_presence`, `integrations`, `integrations_http`, `integrations_editors`, `appstudio_models` and `appstudio_sample_rows` become `false`; `allowed_tenants` lets no account sign in; `allowed_tenants_fail_closed` becomes `true`; `allowed_run_workspaces` and `allowed_capacities` allow no runs in Fabric; `keep_in_fabric_workspaces` keeps every workspace in Fabric; `integrations_max_permissions`, `integrations_extensions`, `appstudio_providers` and `appstudio_hosts` allow none; `receipt_redactions` leaves out every part.
- **Any other key has the wrong kind of value**: it's ignored, and the person's own choice or the default applies.
- **A value out of its range** (for example `sql_page_rows` above 10000): it's ignored, and the person's own choice or the default applies. **Settings > Help and about** says so.

With no policy file at all, nothing is restricted. **Settings > Help and about** lists every problem in the file and what KratosForge did about it. Check there after you push a new file.

`fabric_view_sign_in_hosts` is also read by the app itself, not the engine: an unreadable file, a value that isn't a list, or an entry that isn't a host name adds no sign-in host. The last copy of the file isn't used for it. A Group Policy key that is there but can't be read also adds no sign-in host, whatever the file says.

`auto_update` and `channel` are also read by the app's updater, which follows the same last copy while the file can't be read. With no copy, or for a wrongly typed `auto_update`, it treats them as no setting, so the app keeps updating itself on the channel chosen in Settings (Stable unless someone picked Preview). The updater also reads `auto_update` and `channel` from Group Policy, and a value set there wins over the file's, so a `channel` set only by Group Policy decides which release the app updates to, as Settings shows.

Every key is optional. More detail is in [permissions.md: Rolling out to your organization](permissions.md#rolling-out-to-your-organization).

> With about 5,000 people, consider `"show_preview": false` for most of them and a pilot group with it on. The features it turns off haven't been tried on a live tenant ([what is tested](README.md#what-is-tested-and-what-isnt)).

## 5. Plan workspaces and capacity

Notebooks and SQL queries can use any lakehouse a person can open. The **metadata framework** expects a particular shape, so plan it before a team starts.

| What | How many | Holds |
| --- | --- | --- |
| **Environment workspaces** | One each for Dev, Test and Prod, per project | One lakehouse per layer (`LH_Bronze`, `LH_Silver`, `LH_Gold`, or whatever layers the project has), plus `LH_Meta` for run logs, checks and watermarks. |
| **Keys workspace** | One for the organization, shared by Dev, Test and Prod and by every project ([one keys database](platform.md#one-keys-database-for-dev-test-and-prod), Preview) | `SQL_Keys`, with one table per business key (`keys.customer`, `keys.product`), and `UDF_Keys`. Customer ABC gets the same key in every environment. Without the platform, each environment keeps its own `LH_Keys` instead ([metadata-guide.md](metadata-guide.md#8-surrogate-keys)). |

Things to know:

- **Dev can stay on the PC.** A new project's Dev keeps its tables in a `.local` folder on the developer's PC. It needs no workspace until someone assigns one in **Data mesh > Environments and promote**.
- **Test and Prod lakehouses are created by the app** on the first promote. You don't create them by hand.
- **Capacity.** Lakehouses need a workspace on a Fabric capacity (F SKU, or a trial). Runs on a PC start no Fabric job, though their OneLake reads and writes still use some of it. Features that deliberately run in Fabric do: Run in Fabric, Fabric schedules, environments set to **Runs on: Fabric**, Optimize (Fabric's table maintenance job), and semantic models. **Optimize > Cost and savings** estimates how much.
- **Workspaces can be created from the app** (**Data mesh > Environments and promote > Assign workspace > Create a new workspace**) if people are allowed to create workspaces.

## 6. Give people access

KratosForge never gets more access than the person using it. It uses their own Fabric workspace roles.

| Person | Role they need | On |
| --- | --- | --- |
| Someone exploring data and running notebooks | **Viewer** to read, **Contributor** to write tables | The workspaces whose lakehouses they use |
| A data engineer building a metadata project | **Contributor** or higher | Each environment workspace they run, and the Keys workspace |
| Someone who promotes to Test or Prod | **Contributor** or higher | The target environment's workspace and the Keys workspace |
| Someone who manages access from the app's **OneLake > Access** tab | **Admin** | The workspace |

Using security groups for these roles makes [working across teams](teams.md) much easier than adding people one by one.

## 7. Optional extras

| Extra | What to set up | Used by |
| --- | --- | --- |
| **Secrets in notebooks** | An Azure Key Vault; give people the **Key Vault Secrets User** role on it; may need your own app registration with the Azure Key Vault permission ([permissions.md](permissions.md#what-each-feature-uses)) | `notebookutils.credentials.getSecret` on the PC |
| **Incident alerts** | In a Teams channel, add the **Workflows** template "Post to a channel when a webhook request is received" and copy its address. Or a Power Automate flow's HTTP trigger (`flow:https://...`), or email (`mailto:...`, through the company mail server) | **Settings > Notifications** or Freshness on an entity: new incidents (late and failed tables) are sent there |
| **OneLake shortcuts to ADLS Gen2 or Amazon S3** | A cloud connection in Fabric (**Settings > Manage connections and gateways**) | **OneLake > Shortcuts > New shortcut** |
| **OneLake security (data access roles)** | Turn on OneLake security on the lakehouse in Fabric | **OneLake > Access** table-level roles |
| **A headless agent on a server** | A managed identity (no app registration), or an app registration with a certificate; the **Service principals can use Fabric APIs** tenant setting; Contributor on the workspaces | [agent.md](agent.md) |

## 8. Check it works

Have one person do this on a PC with the app installed:

1. Start KratosForge and **Sign in**. Expected: Home says "Welcome back".
2. Open **Workspaces**. Expected: the workspaces they can open in Fabric. If it's empty, they have no workspace roles yet.
3. Open **OneLake**, expand a lakehouse, and choose **SQL query**. Run `SELECT * FROM <a table> LIMIT 10`. Expected: rows. This proves OneLake access from outside Fabric works.
4. **Create > Notebook**, **Add data items**, attach a lakehouse they can write to, and run:

   <!-- example: illustrative -->
   ```python
   import polars as pl
   from fabric_desktop import lakehouse
   lakehouse.write_table(pl.DataFrame({"ok": [1]}), "dbo.fabric_desktop_check")
   ```

   Expected: the table shows in Fabric (refresh the lakehouse there if it shows under **Unidentified**). Delete it afterwards.
5. If anything fails, the bell (Activity) has the error with its details. [Troubleshooting](troubleshooting.md) lists the common ones.
