# Backlog

Ids come from the app-studio lane (WR-770 to WR-789) in `docs/product/operations/story-ids.json`. Order
is the build order. **Gate** says what has to happen before the story starts: a mockup Chris approves
(new screens), a Security design read, or a card go for a run against the test workspace.

| Id | Story | Priority | Gate |
| --- | --- | --- | --- |
| WR-770 | Program plan (this folder) | P0 | None |
| WR-771 | Fabric App project kind: import a Rayfin project and build its manifest | P0 | Security reads the manifest and YAML parsing |
| WR-772 | Preflight: deterministic checks with fixes | P0 | Security reads the parsing |
| WR-773 | Rayfin CLI driver, read-only commands: versions, sign-in status, deploy dry run | P0 | Security design read (process launch, arguments) |
| WR-774 | External access validation | P0 | Card go for the live check (test workspace) |
| WR-775 | Configuration screen with progressive disclosure | P0 | Mockup |
| WR-776 | Data sources and connectors in the manifest | P1 | Mockup (part of WR-775) |
| WR-777 | Template catalog | P1 | Mockup |
| WR-778 | Embedded terminal and AI CLI adapters | P0 | Security design read, mockup |
| WR-779 | AI instructions generated from the manifest | P0 | Security reads prompt building |
| WR-780 | Change checkpoints with Git, undo and redo | P1 | None |
| WR-781 | Run locally and preview | P0 | Mockup |
| WR-782 | Deploy: preview, confirm, deploy, verify, history, rollback, publish as | P0 | Security read; card go for each live deploy (test workspace) |
| WR-783 | Sharing check after deploy | P2 | None |
| WR-784 | Design pane for an app's theme | P2 | Mockup |
| WR-785 | Edit text in place and pin an element as agent context | P2 | Mockup |
| WR-786 | Open in VS Code | P2 | None |
| WR-787 | App inventory: every app the person can see, with status and owner | P1 | Mockup |
| WR-788 | Learning loop: a deploy failure that preflight missed becomes a proposed rule, kept on this PC | P2 | Card go (new feature) |
| WR-789 | Reserved | — | — |

## Stories

### WR-771 Import a Rayfin project

Read `rayfin/rayfin.yml`, `rayfin-template.yml`, `package.json` files and entity sources from a folder
the person picks, and build a manifest. Nothing in the folder changes.

- Imports the Santa tracker layout: static hosting public, functions with application identity, data
  `mssql`, Fabric SSO with Entra exchange, password sign-in off.
- YAML is read with `safe_load`; duplicate keys, aliases that expand past a limit and files over 1 MB
  are refused with a plain reason.
- A value that looks like a secret (key, token, password, connection string) is never copied into the
  manifest; the finding names the file and key only.
- The manifest round-trips: save, load and compare give the same JSON.

### WR-772 Preflight

Findings with id, level, evidence and fix for: Pro with functions, storage, anonymous entities or
public hosting; data on without a dialect; dialect not matching the workspace kind; `@text()` without
`max`; many-to-many or composite keys; password sign-in as the only deployed method; redirect URIs
with no localhost for local runs; project folder in OneDrive; static build folder over 100 MB;
scheduled-function requests; Rayfin 1.x project with a 2.x CLI; `@authenticated('*')` write access;
Lakehouse chosen as a transactional database; embedded report with no organization Entra app.

- Every rule has a firing test and a quiet test.
- Facts it can't read give "Unable to verify" findings, never a pass.

### WR-773 Rayfin CLI driver (read-only)

`rayfin --version`, `rayfin login status --json`, `rayfin up --dry-run --json --workspace-id <guid>`,
plus Node, npm and Git versions.

- Fixed argument lists; GUIDs validated; no shell; time limit; cancel ends the tree.
- A reply that isn't the documented JSON is reported as an error with the redacted output.
- Tested against a fake CLI that prints recorded replies, including failures and exit codes 1 to 3.

### WR-774 External access validation

Gives one of four results with evidence, from workspace capacity kind, tenant settings (admin only)
and the manifest's audience. Never changes a setting. Tested with recorded tenant settings for: admin
with anonymous on for everyone, on for a group, off; non-admin (Unable to verify); Pro workspace.

### WR-778 Embedded terminal and AI CLI adapters

ConPTY session per project in the Tauri shell, ANSI rendering, resize, copy and paste; adapters for
Claude Code, Codex CLI, Gemini CLI and a shell. The agent starts in the project folder with its own
permission prompts. Logs are redacted. Nothing typed into a description or found in a file is run as a
command. Built only after the Security design read and an approved mockup.

### WR-782 Deploy

Preview, confirm, deploy, verify and record, as in [Architecture](architecture.md#deploy-verify-history).
`--force` only after a confirmation that names the destructive change. Live checks run on the test
workspace only, each with a card go.
