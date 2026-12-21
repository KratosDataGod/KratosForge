# Target architecture

```
App Studio page (Fabric App project)
  ├─ Configuration (progressive: identity → audience → auth → database → sources → features)
  ├─ Terminal (AI coding agent or shell)        ── Tauri pseudo console, one per project
  ├─ Preview (rayfin dev)                       ── managed process, preview pane
  └─ Deploy (preview → confirm → deploy → verify → history)
        │
Engine (sidecar)
  ├─ fabricapps/manifest.py     versioned app manifest: the source of truth, no secrets
  ├─ fabricapps/rayfin_project  reads rayfin.yml, rayfin-template.yml, package.json, entity files
  ├─ fabricapps/preflight.py    deterministic checks → findings with fixes
  ├─ fabricapps/access.py       external access validation (tenant settings, licence, workspace)
  ├─ fabricapps/rayfin_cli.py   Rayfin CLI driver: fixed argv, JSON in, JSON out
  ├─ fabricapps/instructions.py AI instructions generated from the manifest
  └─ fabricapps_service.py      engine methods (fabricapps_*), audit, history
```

## App manifest

`kratosforge-app.json` in the project's root, versioned (`"manifest": 1`). It holds the choices on the
configuration screen: identity (name, description, owner), audience (internal, external, public,
customer, partner), auth (Fabric SSO, roles, anonymous entities), database (none, app database, SQL
database, Warehouse, Lakehouse for analytics only, external), data sources (each with its own kind,
item, identity and access), features (functions, storage, static hosting, embedded report) and the
target workspace kind (capacity or Pro).

- It never holds a token, password, key or connection string. Loading refuses a manifest with a
  field that looks like a secret.
- `rayfin.yml` is generated from it where the manifest owns a setting, and read back when imported.
  A difference between the two is shown, never silently overwritten.
- It is plain JSON with a schema, so an AI agent can read it but KratosForge validates every change.

## Preflight

A pure function from (manifest, project files, tool versions, workspace facts) to findings. Each
finding has an id, a level (error, warning, info), the evidence, and a fix in plain words. Errors block
deploy. Rules come from the [knowledge base](knowledge-base.md); each rule has a test that shows it
firing and one that shows it quiet.

Facts it can't read are findings too ("Unable to verify with current permissions"), never assumed.

## External access validation

Reads, in order: the workspace's capacity kind (capacity, trial, Pro), tenant settings through
`GET /v1/admin/tenantsettings` when the person is a Fabric admin (the Fabric Apps workload, anonymous
data access and its security groups), and the manifest's audience. Result: Supported, Supported with
configuration changes (which setting, who changes it), Unsupported (why), or Unable to verify with
current permissions (which fact, who can check it). It never changes a tenant setting.

## Rayfin CLI driver

- Finds the CLI in the project's `node_modules/.bin`, or `rayfin` through `trusted_cli`; never from the
  current folder or a network share.
- Every call is a fixed argument list built in code from validated values (workspace GUIDs, known
  subcommands). Nothing from the manifest, a description, a dataset or an AI reply becomes a shell
  string. No `shell=True`.
- Always passes `--json` and parses the reply; a reply that isn't the expected JSON is an error, not a
  success.
- `--force` and destructive schema applies are passed only after a confirmation that names the change.
- Child processes run in a job object with a time limit; Cancel ends the tree.
- Output is redacted before it's logged or shown.

## Embedded terminal and AI CLI adapters

- A pseudo console (ConPTY) in the Tauri shell, one session per project, rendering ANSI.
- An adapter per agent (Claude Code, Codex CLI, Gemini CLI, plain shell) says how to find it, how to
  start it in the project folder and where its instructions file lives. The adapter only starts the
  program; the person types to it.
- Generated instructions are written to the agent's own file (`AGENTS.md` section, `CLAUDE.md`), built
  from the manifest by code, with no secrets and no text copied from datasets or descriptions
  unescaped. Microsoft's Rayfin AI files are kept as they are.
- The agent's permission prompts are never bypassed: no "skip permissions" or auto-approve flags.
- Session logs are redacted and kept on this PC only.

## Deploy, verify, history

Preview (`rayfin up --dry-run --json` plus preflight) → confirmation naming the workspace (typed for
Prod-like workspaces; anything public or external called out) → `rayfin up --json` → verify
(`rayfin up status --json`, the hosting URL answers, a smoke test) → history entry (commit, workspace,
time, result). Rollback redeploys a recorded commit through the same preview.
