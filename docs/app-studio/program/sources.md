# Sources reviewed

Checked 2026-12-03. The knowledge base uses only what these sources show; where a learning came from
a source we couldn't read, it isn't in the knowledge base.

## Reviewed

| Source | What it gave |
| --- | --- |
| The North Pole Mission Control Fabric App (Santa tracker), its repository: `rayfin/rayfin.yml`, `rayfin-template.yml`, the packages (data, functions, shared, frontend), README and agent skills | A working capacity-backed app on Rayfin CLI 1.36.2: public static hosting with no anonymous data, a signed-in crew mode, functions with application identity, Entra exchange, a Universal App template with packs, the npm 10 install bug and its fix |
| Microsoft's Fabric Apps documentation (about 40 pages: overview, CLI reference, deploy, hosting, data models, permissions, anonymous access, authentication, connectors, functions, storage, licensing, pricing, troubleshooting, source control, dev and prod, GitHub Actions, Claude Code, Copilot and VS Code recipes, AI agent rollout, templates) | The platform's supported capabilities, limits and documented errors |
| The Rayfin CLI 2.1.0 package and its bundled guide (`@microsoft/rayfin-cli`, `@microsoft/create-rayfin`, `@microsoft/rayfin-guide`) | Commands, JSON outputs, exit codes, known limitations, the 2.0 upgrade, template registries, AI files (`rayfin init ai-files`), Pro workspaces |
| Power BI Desktop for Apps (preview) documentation | Requirements, the chat and design surfaces, data limits, publish behavior: the parity yardstick |
| The shared AI commons repository (standards, the KratosForge project status and handoffs) | Working rules, and the description of the Fabric command center app |
| This repository: App Studio (spec, PBIR, Design, Describe and Ask, publish), sign-in, the Fabric client, the Power BI embed, the MCP server and agent setup, process and secret handling | What to reuse (see [Current state](current-state.md)) |

## Not reachable

These may hold learnings that aren't in this plan. If any of them matter, they need the owner to share
them; nothing in the plan depends on guessing what they say.

| Source | Why it couldn't be read |
| --- | --- |
| Past AI conversations, including the ones that built the Santa tracker and earlier apps | Conversation history isn't available to a working session. Only what landed in repositories and docs is used |
| Local folders on the owner's PC (the Power BI Desktop for Apps project folder, the Rayfin home folder, other app folders) | Folder access to that PC isn't granted to this work |
| The Fabric command center app's source | Its repository holds only a README and licence so far |
| Earlier Power BI apps (external, anonymous and write-back examples, and the lead generation app) | No repository or folder for them was found |
