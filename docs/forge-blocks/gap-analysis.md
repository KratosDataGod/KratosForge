# Gap analysis

Each row is a capability the initiative asks for, what KratosForge has today, and the gap. "Story" names
the backlog item that closes it ([Backlog](backlog.md)).

## Components and library

| Capability | Today | Gap | Story |
| --- | --- | --- | --- |
| Reusable configurable components | Fixed snippets; Wrangler steps on one output | Block definition, parameters, validation, multi-engine code generation, tests | WR-851 |
| 50 tested components | 0 | 8 in the engine slice; 42 more in batches | WR-851, WR-865..870 |
| Graphical configuration | Wrangler's step dialog only | A panel generated from block parameters, with column pickers from the live dataframe | WR-852 |
| Inspect and edit generated code before insert | Wrangler shows its code | Code preview in the panel; inserted code is plain and editable | WR-852 |
| Personal library (offline) | SQL templates `mine` only | Asset files for cells, blocks and notebooks; versions; favorites; search | WR-851 (engine), WR-853 (screen) |
| Project library (Git) | SQL templates in repos | Same places for assets | WR-853 |
| Enterprise library | Central workspace exists; no asset distribution | Distribute approved assets through the central workspace | WR-872 |
| Import, export, clone, versioning | SQL templates import/export | Asset import as untrusted, export, clone across libraries, history | WR-851 |
| Template updates don't overwrite customizations | Notebook templates refuse released-cell edits | `customized` and `upgrade_available` status; regenerate only by choice | WR-851 |

## Notebook experience

Most notebook rows are already *Have* in `docs/product/editor-parity.md`. The gaps are about reuse and
guidance, not editing:

| Capability | Today | Gap | Story |
| --- | --- | --- | --- |
| Search the component library from the notebook | Snippet list, no search | Block search in the panel and the palette | WR-852, WR-857 |
| Insert one or several related cells | One snippet cell | A block inserts its Markdown and code cells together | WR-852 |
| Save selected cells as an asset; save a notebook as a template | none | Save from cell multi-select and from the notebook menu | WR-875 |
| Contextual actions on a selected dataframe, without AI | Wrangler on table outputs | Suggested blocks for a dataframe in Variables (profile, cleanse, validate, key) | WR-856 |
| Runtime and dependency visibility per component | none | Each block shows its engine, dependencies and per-runtime status | WR-852 |
| Portability assessment before deployment | Databricks export notes | Scan cells for block markers and engines; show what changes and manual steps | WR-860 |

## Academy integration

| Capability | Today | Gap | Story |
| --- | --- | --- | --- |
| Open a guided notebook from a lesson | Exercises run in Academy's own editor | "Open in notebook" with the exercise's data and the block pre-configured | WR-854 |
| Lesson to component and component to lesson | none | `academy` ids on blocks; block links on lessons | WR-854 |
| Standard 10-question lesson structure | Exercise format has scenario, hints, explanation | Lesson template that answers all ten, plus wrong implementations and validation | WR-855 |
| Save a completed exercise to the library | none | "Save to my library" after a passing check | WR-854 |
| Progressive paths (Foundations to Architect) | One certification path | Path map across existing content, coordinated with the Academy program | WR-877 |
| End-to-end scenarios | Notebook templates (parts) | Five scenarios with data, expected outputs and automated checks | WR-871 |
| Ranks for validated outcomes | Ranks exist | Achievements for verified results, never repeated runs | WR-873 |

## Portability

| Capability | Today | Gap | Story |
| --- | --- | --- | --- |
| Compatibility indicator per component | none | verified / partial / unverified / unsupported per runtime, from recorded runs | WR-851 |
| Local Apache Spark verification | Notebook templates checked on local Spark once | Recorded per block, re-runnable | WR-851 |
| Fabric Spark and Databricks verification | none for components | Live runs on `kf_tenant_test` and a Databricks workspace, after a tap | WR-861, WR-862 |
| KratosForge local `spark` (DuckDB API) | Used by notebooks | Run PySpark block tests on it; record partials honestly | WR-876 |
| Cross-runtime key consistency | Registry and Spark templates trim differently | One canonical rule, proven by tests | WR-864 |

## Programmatic and agent access

| Capability | Today | Gap | Story |
| --- | --- | --- | --- |
| CLI | `templates` for notebook templates | `blocks list/show/generate/verify/save/library` | WR-851 |
| Declarative composition | none | A recipe (sequence of block configurations) that writes a notebook | WR-859 |
| External AI agent integration | Integration registry, MCP, local API | Read-only block capabilities: list, describe, generate (no execution) | WR-858 |
