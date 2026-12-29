# App Studio program: a full IDE for Microsoft Fabric Apps

This folder is the plan for the next stage of App Studio, started on 2026-12-03. Today
[App Studio](../../app-studio.md) designs and publishes Power BI reports (PBIR) from a spec. The program
turns it into the place where someone builds, runs, tests, debugs, deploys and looks after a
**Microsoft Fabric App** (the `AppBackend` item made by the Rayfin SDK and CLI) without leaving
KratosForge, including people who have never written code.

**Parity first, then better.** The yardstick is Power BI Desktop for Apps (preview). Nothing here
claims parity without evidence; the [parity matrix](parity.md) says what is verified, what is
missing and how each row will be proved. "Better" means measurable gains (fewer steps, fewer failed
deploys, problems found before deploy instead of after), not adjectives.

## Status

Planning and the first engine slice (2026-12-03). Nothing in this folder is a shipped feature unless
the page says so and links the merged change. New screens wait for a mockup Chris has approved; any
run that touches Fabric needs his go on a card and uses the test workspace only.

## The deliverables

| # | Deliverable | Page |
| --- | --- | --- |
| 1 | Sources reviewed, and the ones that couldn't be reached | [Sources](sources.md) |
| 2 | Current state: what KratosForge already has to reuse | [Current state](current-state.md) |
| 3 | Fabric App development knowledge base, each learning mapped to where it lives in the product | [Knowledge base](knowledge-base.md) |
| 4 | Parity matrix against Power BI Desktop for Apps | [Parity matrix](parity.md) |
| 5 | Target architecture: app manifest, Rayfin CLI driver, preflight, AI terminal | [Architecture](architecture.md) |
| 6 | Security and privacy design (what Security reads before each part is built) | [Security](security-privacy.md) |
| 7 | Prioritized backlog with acceptance criteria | [Backlog](backlog.md) |
| 8 | Roadmap and the first vertical slice | [Roadmap](roadmap.md) |
| 9 | Working, tested functionality | The stories in the backlog, each as its own reviewed pull request |

## Principles this plan holds to

- **Drive Microsoft's tools, don't rebuild them.** The Rayfin CLI already provisions, deploys and
  reports in JSON. KratosForge calls it with fixed argument lists and reads its JSON; it doesn't
  re-implement the deployment API.
- **Every setting drives behavior.** A choice on the configuration screen either changes the manifest,
  a generated file, a preflight rule or a CLI call. A control that does none of these isn't added.
- **"Can't verify" is never "enabled".** Tenant settings, licences and workspace capacity are read
  through supported APIs where they exist. When a fact can't be read with the person's permissions the
  result says "Unable to verify with current permissions", and nothing proceeds as if it were on.
  KratosForge never changes a tenant setting.
- **AI-ready, not AI-dependent.** Every step works without an AI model. An AI coding agent (Claude
  Code, Codex CLI, Gemini CLI) is a guest in the project: it gets generated instructions with no
  secrets, keeps its own permission prompts, and its changes are checked like anyone else's.
- **Nothing reaches Fabric unseen.** Deploys show what will change, need a confirmation that names
  the workspace, refuse Prod-like workspaces without the typed name, and record history for rollback.
