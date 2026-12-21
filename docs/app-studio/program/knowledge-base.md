# Fabric App development knowledge base

Each learning names its source (see [Sources](sources.md)) and where it goes in the product: a **UI**
option, a **validation**, a **template**, a **generated** config, an **AI** instruction, a
**preflight** check, a **test**, a **safeguard** or **troubleshooting** text. Versions are the ones
checked on 2026-12-03 (Rayfin CLI 2.1.0; the Santa tracker on 1.36.2).

Source key: **MS** Microsoft's Fabric Apps docs, **CLI** the Rayfin CLI 2.1.0 guide, **ST** the Santa
tracker repository, **PBI** Power BI Desktop for Apps docs.

## Platform and licensing

| Learning | Source | Goes to |
| --- | --- | --- |
| A Fabric App is the `AppBackend` item; the Rayfin CLI (`@microsoft/rayfin-cli`) provisions it with `rayfin up` | MS, CLI | Architecture (CLI driver) |
| A Fabric (Free) licence can't create apps. Pro can, in a Pro workspace, with limits. Capacity or trial has every feature | MS | Preflight, UI (workspace picker shows what each workspace allows) |
| Pro limits: PostgreSQL database capped at 1 GB, no functions, no file storage, no anonymous data access, no public sites | MS | Validation (Pro + any of these is an error, before deploy) |
| The "Fabric Apps" workload must be on in the tenant | MS | Preflight (read tenant settings; "Unable to verify" when not admin) |
| Anonymous data access is a tenant setting, off by default, possibly limited to security groups, and also needs the `anonymous` role on an entity. All controls must allow it | MS | Preflight, UI (external access result), AI instruction |
| When the tenant blocks it, applying the schema fails with HTTP 403 `ANONYMOUS_DATA_ACCESS_BLOCKED_BY_TENANT_ADMIN` | CLI | Troubleshooting (map the error to the setting) |
| Public static hosting (`assetAccess: public`) is separate from anonymous data. An app can be public with no anonymous tables, signing people in only for writes | MS, ST | UI (audience choice explains the difference), template |
| Fabric App external access, Publish to web and external sharing of Power BI items are three different things | MS | UI copy, validation (never infer one from another) |
| Private links and outbound access protection aren't supported | MS | Preflight (warn when the workspace or tenant uses them, where readable) |

## Project, build and tooling

| Learning | Source | Goes to |
| --- | --- | --- |
| `rayfin/rayfin.yml` declares services: auth, data (with `dialect`), functions, storage, staticHosting, connectors | MS, CLI, ST | Generated (from the manifest), validation |
| `services.data.enabled: true` without a `dialect` fails | MS | Validation |
| `mssql` on capacity, `postgresql` on Pro | MS, CLI | Generated (dialect follows the workspace kind) |
| `npm install` on npm 10 can stop with "Cannot read properties of null (reading 'edgesOut')"; `npx npm@11 install` works | ST | Preflight (npm version), troubleshooting |
| The static zip can't exceed 100 MB; source maps and large assets are the usual cause | MS | Preflight (measure the build folder), troubleshooting |
| A static-only deploy updates an existing app; it can't make the first one | MS | Validation (first deploy uses full `rayfin up`) |
| Initial deploy takes 2 to 5 minutes, static-only 30 to 60 seconds | CLI | UI (progress expectations) |
| Most commands print JSON (`--json`); exit codes 0 ok, 1 failed, 2 cancelled, 3 warnings (AI files) | CLI | Architecture (CLI driver reads JSON, not text) |
| `rayfin up --dry-run --json` shows what would change | CLI | Deploy preview |
| `--force` allows destructive schema changes | CLI | Safeguard (never passed without a typed confirmation) |
| Templates come from `rayfin-template.yml` and registries; built-ins are the Universal App and to-do app; the data app template suits semantic models | CLI, ST | Template catalog |
| `rayfin init ai-files install` writes AGENTS.md, `.mcp.json` and the Rayfin skill, tracked in `rayfin/.lockfile.json` | CLI | AI instruction (KratosForge adds its own section, never overwrites Microsoft's) |
| Rayfin 2.0 is a breaking upgrade (`RayfinClient.create`, projections); the guide has an upgrade prompt | CLI | Preflight (detect 1.x projects), AI instruction |
| Global and local CLI versions can differ and confuse commands | MS | Preflight (report both) |
| A project folder in OneDrive isn't supported by Power BI Desktop for Apps, and KratosForge keeps local files out of OneDrive | PBI | Preflight, validation |
| `types.ts` in shared code is generated; don't hand-edit it | ST | AI instruction |

## Data and schema

| Learning | Source | Goes to |
| --- | --- | --- |
| `@text()` without `max` becomes `NVARCHAR(MAX)` on SQL Server and breaks GraphQL metadata (HTTP 500) | MS, CLI | Preflight (scan entity files), AI instruction, test |
| No many-to-many relationships (use a join entity), no composite keys, no raw SQL through the generated API | MS, CLI | Validation, AI instruction |
| Adding columns is fine; renaming, retyping or removing them isn't supported without destructive apply | CLI | Deploy preview (flag destructive changes), safeguard |
| The code is the source of truth; never edit the remote schema by hand | MS | AI instruction, troubleshooting |
| `@authenticated('*')` lets every signed-in user read and write a table | ST | Validation (warn on write access for all), UI (roles summary) |
| Don't recommend a Lakehouse for transactional data; use the app database or a SQL database | Program brief, MS | UI (database choice), validation |

## Auth, functions and connectors

| Learning | Source | Goes to |
| --- | --- | --- |
| Deployed apps sign in with Fabric SSO only; email and password work only locally | CLI | Validation (password auth can't be the deployed method) |
| `allowedRedirectUris`, `returnOrigin` and `fabricPortalUrl` must match the environment, or SSO reports an origin mismatch | MS, ST | Generated, troubleshooting |
| `ensureSignedInWithFabric()` must be called from a user gesture, or the popup is blocked | MS | AI instruction, troubleshooting |
| Functions run with the application identity or the caller's; SQL connectors default to application auth on 1.36.2; semantic model connectors are delegated only | MS, ST | UI (identity choice per source), validation |
| Fabric App sign-in doesn't issue Power BI embed tokens; embedding a report needs the organization's own Entra app | AI commons (command center notes) | Validation, UI (warn when "embed a report" is chosen) |
| Function secrets are set with `rayfin secret set`, which prompts on a real terminal and refuses when `CI=true` | MS | Architecture (terminal), safeguard (secrets never in files or prompts) |
| There's no function scheduler | ST | Validation (refuse "scheduled function" features), AI instruction |
