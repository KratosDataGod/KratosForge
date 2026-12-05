# Parity matrix: Power BI Desktop for Apps

The capabilities come from Microsoft's Power BI Desktop for Apps (preview) documentation, read on
2026-12-03. **Status** is one of: Verified (a merged change and a test prove it), Partial, Missing, or
Better (parity verified plus a measured gain). Nothing is Verified until the evidence column links the
proof. Story ids are in the [backlog](backlog.md).

| # | Microsoft capability | KratosForge today | Evidence | Missing | Acceptance (and test) | Depends on | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| P1 | Create an app project from a template | PBIR projects from templates | `appstudio/templates.py` | Fabric App project kind, Rayfin templates | Creating from each catalog template gives a project that passes `rayfin up --dry-run` (engine test with a fake CLI; one live check) | WR-771, WR-777 | Missing |
| P2 | Open an existing app project | Import of `.KFApp` folders | `appstudio/project.py` | Import of a Rayfin project folder | Importing a Rayfin project reads `rayfin.yml`, entities and template and builds the manifest without changing a file (test on the Santa tracker layout) | WR-771 | Missing |
| P3 | Chat to build or change the app, with a model picker | Describe and Ask with the person's own model, plans approved before they apply | `docs/app-studio.md` | Changes to app code (not a spec) | An AI coding agent chosen by the person (Claude Code, Codex CLI, Gemini CLI or a shell) runs in the app's folder with generated instructions | WR-778, WR-779 | Missing |
| P4 | Interactive permissions for the agent | Plans need approval | `appstudio_service.py` | Agent permission prompts in the app | The agent's own prompts appear in the terminal untouched; KratosForge never passes a flag that skips them | WR-778 | Missing |
| P5 | View and Edit modes; a Design pane for theme, fonts, colors and spacing | Design pane for PBIR specs | `app/ui/appstudio.js` | Design edits on a Fabric App's theme | Theme changes write the app's theme file and show in the running preview | WR-784 | Missing |
| P6 | Edit static text in place; pin an element as chat context | None for apps | — | Both | Edited text saves to source; a pinned element's file and selector go into the next agent prompt | WR-785 | Missing |
| P7 | Undo and redo | Undo and redo for specs | `appstudio/edit.py` | For app code | Each agent or design change is a Git commit in the project; undo restores the last one | WR-780 | Missing |
| P8 | Local preview | Preview with sample numbers for reports | `appstudio/sample.py` | Running `rayfin dev` and showing it | Run starts the dev server as a managed process, shows it in a preview pane, and Stop ends every process it started | WR-781 | Missing |
| P9 | Data pane over service-hosted semantic models | Semantic model metadata discovery | `appstudio/discovery.py` | Connector setup for apps | Choosing a model adds a delegated semantic model connector to the manifest | WR-776 | Partial |
| P10 | Open in VS Code | VS Code setup for notebooks | `vscode_setup.py` | For app projects | One button opens the project folder in VS Code | WR-786 | Missing |
| P11 | Publish to a capacity workspace; later publishes update the same item | Publish PBIR with check, fingerprint and typed name | `appstudio/publish.py` | Deploying an `AppBackend` | Deploy runs preflight and `rayfin up --dry-run --json`, shows the changes, needs the workspace name typed, then runs `rayfin up --json` and records the result | WR-772, WR-773, WR-782 | Missing |
| P12 | Publish as a new item | Save As | `appstudio/project.py` | For apps | Publish as asks for a new name and never touches the existing item | WR-782 | Missing |
| P13 | Recipients need Read on the models | None | — | Sharing check | After deploy, the check lists models the app uses and whether sharing grants Read (read-only) | WR-783 | Missing |
| P14 | Requirements check (Windows 11, Power BI Desktop version, GitHub Copilot licence) | None | — | KratosForge's own requirements check | Preflight lists Node, npm, Rayfin CLI (global and local), Git and the chosen AI CLI with versions and fixes | WR-773 | Missing |

## Where KratosForge goes further

These are measured gains, each tied to a story; none is claimed until its test exists.

| Gain | Measure | Story |
| --- | --- | --- |
| Problems found before deploy: Pro limits, tenant settings, unbounded text, zip size, OneDrive folder, npm 10, many-to-many | Each known deploy failure in the [knowledge base](knowledge-base.md) has a preflight check and a test that shows it catches the problem | WR-772 |
| External access answered honestly | Supported, Supported with configuration changes, Unsupported, or Unable to verify with current permissions, each with the evidence that led to it | WR-774 |
| No AI needed | Every step from import to deploy works with no AI model connected | WR-771 to WR-774 |
| Any AI coding agent, not one vendor | The same flow with Claude Code, Codex CLI, Gemini CLI or a plain shell | WR-778 |
| Not limited to semantic models | SQL database, Warehouse and Lakehouse sources through Rayfin connectors | WR-776 |
| Deploy history and rollback | Every deploy records the commit and workspace; rollback redeploys a recorded commit after the same preview | WR-782 |
