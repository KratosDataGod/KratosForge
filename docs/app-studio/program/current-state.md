# Current state: what KratosForge has to reuse

Audited on main at `aa25ca38` (2026-12-03). The program adds to these; it doesn't build a second copy
of any of them.

## App Studio today

App Studio (Preview) makes **Power BI reports**, not Fabric Apps. A project is a `<name>.KFApp` folder
holding a canonical spec; Design edits it with patch operations and undo; Describe and Ask turn a
description into a plan with the person's own AI model and key; Publish writes one PBIR report to a
workspace after a read-only check, a fingerprint and a typed workspace name
(`sidecar/fabric_desktop/appstudio_service.py`, `appstudio/`, `app/ui/appstudio.js`). That flow
stays. Fabric Apps become a second project kind beside it, sharing the project list, the model
connections and the publish safeguards.

| Need in the program | What exists | Where |
| --- | --- | --- |
| Sign-in to Fabric and Power BI | WAM and MSAL with narrow scopes asked for on first use, a shared token cache | `auth.py` |
| Workspaces, capacities, items, item definitions | Fabric REST client with paging, long-running operations, typed errors, write-outcome-unknown handling | `fabric_api.py` |
| Tenant setting reads | `GET /v1/admin/tenantsettings`, read-only, admin only | `fabric_api.list_tenant_settings`, `tenant_history.py` |
| Showing a Power BI item inside KratosForge | Embed client and token expiry handling | `powerbi_embed.py`, `powerbi_embed_service.py` |
| Finding a CLI safely on PATH | `trusted_cli`: absolute PATH folders only, `.exe` only on Windows, no current-folder lookup | `engines/runtimes.py` |
| Running and ending child processes | Process trees in a Windows job object, cancel that ends everything started, memory and time limits | `kernel_proc.py`, `shell.py` |
| Hiding secrets in output and logs | Value-based redaction for streams, pattern redaction for logs and support bundles | `secret_redaction.py`, `redact.py` |
| Reading YAML without running it | `yaml.safe_load` with duplicate-key and merge-key refusal (Databricks bundles) | `engines/databricks_bundles.py` |
| AI coding agents talking to KratosForge | MCP server over stdio, registered per client (Claude Code, Codex, VS Code and others), capability registry, permissions and audit | `integrations/` |
| Git | Local repositories and Fabric Git integration | `git_service.py`, `fabric_git_service.py` |
| Approvals and audit | Typed-name confirms for Prod, audit trail anchored in the Windows Event Log | `audit.py`, `prod_writes_service.py` |
| Capability registry | Engine capability listing used by docs and MCP | `capability_registry.py` |

## Gaps

| Gap | Why it matters |
| --- | --- |
| No Fabric App (`AppBackend`) project kind | Everything in the program hangs off it |
| No Rayfin CLI driver | Deploy, status, connectors and AI files all come through the CLI |
| No app manifest | The configuration screen needs one source of truth that generates `rayfin.yml` and the AI instructions |
| No preflight for Fabric Apps | The common failures (licence, tenant setting, unbounded text, 100 MB zip, OneDrive folder, npm 10) are only found at deploy time today |
| No embedded terminal (no pseudo console in the Tauri shell) | The "Build with AI" flow runs an AI coding agent in the app |
| No local run and preview for a Fabric App | `rayfin dev` needs a managed process and a preview pane |
| No deploy history or rollback for apps | Rollback is redeploying an earlier commit; KratosForge must record which |
