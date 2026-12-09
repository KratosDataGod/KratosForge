# DP-600 coverage matrix

**Matrix version 1, 2026-12-09.** Built against Microsoft's [DP-600 study guide](https://learn.microsoft.com/credentials/certifications/resources/study-guides/dp-600), skills measured **as of October 19, 2026**, re-read on 2026-12-09: 3 domains, 7 skill areas, 41 objectives, the same words as the planned registry (`sidecar/fabric_desktop/academy/packs/dp-600/certification.json`, snapshot hash unchanged). The page's change log lists one minor change, in *Query and analyze data*, against the previous version.

**How changes are caught.** The weekly study guide check (ACD-020, `.github/workflows/academy-guide-check.yml`) compares the live page with the registry's snapshot hash and opens a draft PR with a crosswalk when Microsoft changes the list. A new matrix version follows any registry change; the version number goes up and this header says what changed.

**Status of everything below: planned.** No DP-600 exercise or question exists yet. Rows move to *built* when the files exist and self-test, and to *live* after review. Nothing here is counted as coverage until it passes the registry checks.

## Columns

- **Reuse:** live DP-700 exercises that teach the same competency, reached through the registry's `shared` links. They are not counted toward the DP-600 exercise target.
- **New exercises:** planned DP-600 exercise ids from the [curriculum plan](curriculum.md).
- **Q:** original practice questions planned for the objective (total 792; minimum target 750). DP-700 questions on shared objectives are not counted.
- **Templates / Capstones:** ids from the [curriculum plan](curriculum.md#templates) and [capstones](curriculum.md#capstones).
- **Local:** the strongest execution category a learner can reach on their own PC with no Fabric subscription. *Local integration* needs Power BI Desktop (free, Windows) and the bridge in story WR-889.
- **Cloud:** what only a real Fabric tenant shows. **O** = an optional cloud lab adds authenticity; **R** = authentic behaviour needs Fabric, so the default path teaches it as a labelled simulation and readiness keeps it at *practised*.
- **KratosForge today:** existing product capability the lessons reuse or link to ("Learn as you work").
- **Docs:** official Microsoft Learn pages, from the registry.

## 1. Maintain a data analytics solution (25–30%)

### 1.1 Implement security and governance

| Id | Objective | Reuse (DP-700) | New exercises | Q | Templates | Capstones | Local | Cloud | KratosForge today | Docs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1.1.1 | Implement workspace-level access controls | C3, E10, E81 | E01, E02 | 18 | T38, T39 | C4 | Local simulation | R: real Entra sign-in and role enforcement | Workspace access view (access.py), Entra groups per domain | [1](https://learn.microsoft.com/fabric/fundamentals/roles-workspaces) [2](https://learn.microsoft.com/fabric/fundamentals/give-access-workspaces) |
| 1.1.2 | Implement item-level access controls | C3, E11, E82 | E03, E04 | 18 | — | C4 | Local simulation | R: sharing and Build permission enforcement | Item permissions in access.py; Share semantic model (semantic_share) | [1](https://learn.microsoft.com/fabric/fundamentals/share-items) [2](https://learn.microsoft.com/fabric/security/permission-model) |
| 1.1.3 | Implement row-level, column-level, object-level, and file-level access control | C3, E12, E13, E14 | E05, E06, E07, E08, E09, E10, E11 | 22 | T06, T09, T38 | C1, C5 | Native local | O: RLS as a role works in Power BI Desktop; R: OneLake security and warehouse RLS enforcement | TMDL reader/writer (tmdl.py) roles; warehouse RLS/CLS checks; masking hardening | [1](https://learn.microsoft.com/fabric/data-warehouse/row-level-security) [2](https://learn.microsoft.com/fabric/onelake/security/get-started-security) |
| 1.1.4 | Apply sensitivity labels to items | E16, E76 | E12 | 18 | — | C4 | Local simulation | R: label inheritance needs a tenant with published sensitivity labels | Sensitive data classification (PB-060, sensitive_scan) | [1](https://learn.microsoft.com/fabric/fundamentals/apply-sensitivity-labels) |
| 1.1.5 | Endorse items | E16, E76 | E13 | 18 | — | — | Local simulation | R: endorsement badges and certification settings | Endorsement read (live check notes: Get Item has no endorsement field) | [1](https://learn.microsoft.com/fabric/governance/endorsement-overview) |

### 1.2 Maintain the analytics development lifecycle

| Id | Objective | Reuse (DP-700) | New exercises | Q | Templates | Capstones | Local | Cloud | KratosForge today | Docs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1.2.1 | Configure version control for a workspace | C3, E06, E07 | E14, E15 | 18 | T42 | C4 | Native local | O: workspace Git sync | Fabric Git integration (fabric_git.py), git_lab | [1](https://learn.microsoft.com/fabric/cicd/git-integration/intro-to-git-integration) |
| 1.2.2 | Create and manage a Power BI Desktop project (.pbip) | — | E16, E17, E18 | 18 | T42 | — | Native local | none | TMDL reader/writer, model dictionary, PBIR inspection | [1](https://learn.microsoft.com/power-bi/developer/projects/projects-overview) |
| 1.2.3 | Create and configure deployment pipelines | C3, E09, E88 | E19, E20 | 18 | T39, T40 | C4 | Local simulation | R: deployment pipeline runs | Deployment preview (PB-041), promote checks | [1](https://learn.microsoft.com/fabric/cicd/deployment-pipelines/intro-to-deployment-pipelines) |
| 1.2.4 | Perform impact analysis of downstream dependencies from lakehouses, warehouses, dataflows, and semantic models | — | E21, E22 | 18 | T44 | C4 | Native local | O: service lineage view | Lineage and impact (depgraph.py, lineage lane) | [1](https://learn.microsoft.com/fabric/governance/impact-analysis) [2](https://learn.microsoft.com/fabric/governance/lineage) |
| 1.2.5 | Deploy and manage semantic models by using the XMLA endpoint | — | E23, E24 | 18 | — | — | Local simulation | R: XMLA endpoint on a capacity | Semantic model deploy paths (OSSIE deployments); knowledge only for live XMLA | [1](https://learn.microsoft.com/fabric/enterprise/powerbi/service-premium-connect-tools) |
| 1.2.6 | Create and update reusable assets, including Power BI template (.pbit) files, Power BI data source (.pbids) files, and shared semantic models | — | E25, E26, E27 | 18 | T45 | — | Native local | O: publishing a shared model | TMDL writer, Forge Blocks library | [1](https://learn.microsoft.com/power-bi/create-reports/desktop-templates) [2](https://learn.microsoft.com/power-bi/connect-data/desktop-data-sources) |

## 2. Prepare data (45–50%)

### 2.1 Get data

| Id | Objective | Reuse (DP-700) | New exercises | Q | Templates | Capstones | Local | Cloud | KratosForge today | Docs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2.1.1 | Create a data connection | — | E28, E29, E30 | 20 | — | — | Native local | O: cloud connections and gateways | Connection profiles (connprofiles.py), connection check | [1](https://learn.microsoft.com/power-query/privacy-levels) [2](https://learn.microsoft.com/power-bi/connect-data/desktop-data-sources) |
| 2.1.2 | Discover data by using OneLake catalog and Real-Time hub | — | E31, E32 | 20 | — | — | Local simulation | R: OneLake catalog and Real-Time hub | Estate browse; no catalog API locally | [1](https://learn.microsoft.com/fabric/governance/onelake-catalog-overview) [2](https://learn.microsoft.com/fabric/real-time-hub/real-time-hub-overview) |
| 2.1.3 | Ingest or access data as needed | — | E33, E34, E35, E80, E81 | 20 | T32 | — | Native local | O: shortcuts and mirroring | Shortcut center, local Delta writes, Copy jobs | [1](https://learn.microsoft.com/fabric/fundamentals/decision-guide-data-store) |
| 2.1.4 | Choose between different data stores | E27, E74 | E36 | 20 | — | — | Local simulation | none | Advisor (advisor.py) data store guidance | [1](https://learn.microsoft.com/fabric/fundamentals/decision-guide-data-store) |
| 2.1.5 | Implement OneLake integration for Eventhouse and semantic models | — | E37, E38 | 20 | — | — | Cloud optional | R: OneLake availability on eventhouse and models | Delta readers (delta_read.py) for OneLake exports | [1](https://learn.microsoft.com/fabric/real-time-intelligence/event-house-onelake-availability) [2](https://learn.microsoft.com/fabric/enterprise/powerbi/onelake-integration-overview) |

### 2.2 Transform data

| Id | Objective | Reuse (DP-700) | New exercises | Q | Templates | Capstones | Local | Cloud | KratosForge today | Docs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2.2.1 | Create views, functions, and stored procedures | — | E39, E40, E41 | 20 | — | — | Native local | O: same SQL on a Fabric Warehouse | SQL editor, warehouse project (sqlproj), T-SQL help | [1](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area) [2](https://learn.microsoft.com/fabric/data-warehouse/develop-procedures) |
| 2.2.2 | Enrich data by adding new columns or tables | — | E42, E43, E44 | 20 | T24 | C2 | Native local | none | SQL editor, notebook templates, date table (elegant BI #788) | [1](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area) [2](https://learn.microsoft.com/fabric/data-warehouse/develop-procedures) |
| 2.2.3 | Implement a star schema for a lakehouse or warehouse | C1, E23, E24, E25 | E45, E46, E47, E48, E49, E50, E51, E52 | 24 | T23, T26, T27, T33, T35, T36 | C1, C3 | Native local | none | Gold dim/fact notebook templates, surrogate key standard, business key registry (meta/keys.py) | [1](https://learn.microsoft.com/power-bi/guidance/star-schema) |
| 2.2.4 | Denormalize data | C1, E35, E78 | E53, E54 | 20 | — | — | Native local | none | SQL editor, notebook templates | [1](https://learn.microsoft.com/power-bi/guidance/star-schema) |
| 2.2.5 | Aggregate data | C1, E36, E70 | E55, E56 | 20 | — | — | Native local | none | SQL editor, Spark/DuckDB aggregates | [1](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area) [2](https://learn.microsoft.com/fabric/data-warehouse/develop-procedures) |
| 2.2.6 | Merge or join data | — | E57, E58, E59, E60 | 20 | T31 | — | Native local | none | SQL editor, PySpark local | [1](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area) [2](https://learn.microsoft.com/fabric/data-warehouse/develop-procedures) |
| 2.2.7 | Identify and resolve duplicate data, missing data, or null values | C1, C2, E25, E37, E38, E39, E57, E58, E68 | E61, E62, E63, E79 | 20 | T25, T28, T29, T30, T34 | C1 | Native local | none | Profiling (profiling.py), Data health | [1](https://learn.microsoft.com/power-query/data-profiling-tools) |
| 2.2.8 | Convert column data types | — | E64, E65 | 20 | T29 | — | Native local | O: Fabric type rules differ in places | Spark/DuckDB coercion rules (spark_coercion.py) | [1](https://learn.microsoft.com/power-query/data-types) |
| 2.2.9 | Filter data | — | E66, E67 | 20 | — | — | Native local | none | SQL editor query plan | [1](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area) [2](https://learn.microsoft.com/fabric/data-warehouse/develop-procedures) |

### 2.3 Query and analyze data

| Id | Objective | Reuse (DP-700) | New exercises | Q | Templates | Capstones | Local | Cloud | KratosForge today | Docs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2.3.1 | Select, filter, and aggregate data by using the Visual query editor | — | E68, E69 | 20 | — | — | Native local | R: Visual query editor | none (service UI only) | [1](https://learn.microsoft.com/fabric/data-warehouse/visual-query-editor) |
| 2.3.2 | Select, filter, and aggregate data by using SQL | — | E70, E71, E72, E73 | 20 | — | — | Native local | O: T-SQL on the SQL analytics endpoint | SQL editor, SQL compare | [1](https://learn.microsoft.com/fabric/data-warehouse/tsql-surface-area) [2](https://learn.microsoft.com/fabric/data-warehouse/develop-procedures) |
| 2.3.3 | Select, filter, and aggregate data by using KQL | C1, E32, E33, E34, E69 | E74, E75 | 20 | — | — | Knowledge | R until the local KQL decision | KQL waits on the local KQL decision (ACD-016) | [1](https://learn.microsoft.com/kusto/query/kql-learning-resources?view=microsoft-fabric) |
| 2.3.4 | Select, filter, and aggregate data by using DAX | — | E76, E77, E78 | 20 | — | — | Local integration | none with Power BI Desktop | none yet: needs the Power BI Desktop bridge (ACP-30) | [1](https://learn.microsoft.com/power-bi/transform-model/dax-query-view) [2](https://learn.microsoft.com/dax/dax-overview) |

## 3. Implement and manage semantic models (25–30%)

### 3.1 Design and build semantic models

| Id | Objective | Reuse (DP-700) | New exercises | Q | Templates | Capstones | Local | Cloud | KratosForge today | Docs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 3.1.1 | Choose a storage mode | — | E82, E83 | 18 | — | — | Native local | R: Direct Lake behaviour | Direct Lake checks (model_directlake.py), TMDL | [1](https://learn.microsoft.com/power-bi/transform-model/desktop-storage-mode) [2](https://learn.microsoft.com/fabric/fundamentals/direct-lake-overview) |
| 3.1.2 | Implement a star schema for a semantic model | — | E84, E85, E86, E124, E125 | 18 | T01, T02, T03, T04, T05, T06, T37 | C1, C5 | Native local | none | TMDL reader/writer, model BPA (model_bpa.py), model dictionary | [1](https://learn.microsoft.com/power-bi/guidance/star-schema) [2](https://learn.microsoft.com/power-bi/transform-model/desktop-relationships-understand) |
| 3.1.3 | Implement relationships, such as bridge tables and many-to-many relationships | — | E87, E88, E89, E90, E91 | 20 | T01, T07, T08 | C3, C5 | Native local | none | TMDL relationships, Direct Lake relationship checks | [1](https://learn.microsoft.com/power-bi/guidance/relationships-many-to-many) |
| 3.1.4 | Write calculations that use DAX variables and functions, such as iterators, table filtering, windowing, and information functions | — | E92, E93, E94, E95, E96, E97, E98, E99, E100, E101, E102, E103 | 26 | T03, T11, T12, T13, T14, T15, T16, T17, T18, T19, T20, T21, T22, T43 | C1, C2, C5 | Local integration | none with Power BI Desktop | OSSIE DAX-to-SQL covers a subset and is never shown as DAX evaluation | [1](https://learn.microsoft.com/dax/best-practices/dax-variables) [2](https://learn.microsoft.com/dax/dax-overview) |
| 3.1.5 | Implement calculation groups, dynamic format strings, and field parameters | — | E104, E105, E106, E107 | 18 | T02, T10, T17, T22, T47, T48 | C2 | Native local | none with Power BI Desktop | TMDL writer (calculation groups, format string expressions) | [1](https://learn.microsoft.com/power-bi/transform-model/calculation-groups) [2](https://learn.microsoft.com/power-bi/create-reports/desktop-dynamic-format-strings) [3](https://learn.microsoft.com/power-bi/create-reports/power-bi-field-parameters) |
| 3.1.6 | Identify use cases for and configure large semantic model storage format | — | E108 | 18 | — | — | Local simulation | R: large format on a capacity | Direct Lake size predictor (model_directlake.predict) | [1](https://learn.microsoft.com/fabric/enterprise/powerbi/service-premium-large-models) |
| 3.1.7 | Design and build composite models | — | E109, E110 | 18 | T05, T49 | — | Native local | O: DirectQuery to a Fabric source | TMDL partitions and storage modes | [1](https://learn.microsoft.com/power-bi/transform-model/desktop-composite-models) |

### 3.2 Optimize enterprise-scale semantic models

| Id | Objective | Reuse (DP-700) | New exercises | Q | Templates | Capstones | Local | Cloud | KratosForge today | Docs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 3.2.1 | Implement performance improvements in queries and report visuals | — | E111, E112, E113 | 18 | T41 | C3, C5 | Native local | none with Power BI Desktop | Model BPA performance rules | [1](https://learn.microsoft.com/power-bi/create-reports/performance-analyzer) |
| 3.2.2 | Improve DAX performance | — | E114, E115, E116 | 18 | T41 | C3, C5 | Local integration | none with Power BI Desktop | Model BPA DAX rules | [1](https://learn.microsoft.com/dax/best-practices/dax-variables) |
| 3.2.3 | Configure Direct Lake, including default fallback and refresh behavior | — | E117, E118, E119 | 18 | T50 | — | Cloud optional | R: real fallback and framing | Direct Lake fallback predictor and guardrails | [1](https://learn.microsoft.com/fabric/fundamentals/direct-lake-overview) [2](https://learn.microsoft.com/fabric/fundamentals/direct-lake-how-it-works) |
| 3.2.4 | Choose between Direct Lake on OneLake and Direct Lake on SQL analytics endpoint | — | E120 | 18 | — | — | Local simulation | R: both Direct Lake flavours | Direct Lake checks | [1](https://learn.microsoft.com/fabric/fundamentals/direct-lake-overview) |
| 3.2.5 | Implement incremental refresh for semantic models | — | E121, E122, E123 | 18 | T46 | — | Native local | R: refresh in the service (policy authoring is local) | TMDL refresh policy | [1](https://learn.microsoft.com/power-bi/connect-data/incremental-refresh-overview) |

## Totals

- Objectives: 41, every one mapped to at least one planned exercise, 18+ questions and official documentation (100% documented coverage; 0% built).
- Planned new exercises: 125 (5 of them professional-development extras beyond the exam bullets, marked in the curriculum).
- Planned original questions: 792.
- Templates: 50. Capstones: 5. Simulated exams: 5.
- Exercises by execution category: Native local 67, Cloud optional 2, Local integration 21, Local simulation 29, Knowledge 6.

## Gap records

Gap ids are the DP-600 registry's own (`gaps` in `packs/dp-600/certification.json`); DP-700 numbers its gaps separately.

| Gap | What can't be done on this PC | Objectives | Plan |
| --- | --- | --- | --- |
| G-01 | Service-side settings, permissions and runs | 1.1.x, 1.2.1, 1.2.3, 1.2.5, 2.1.5, 3.1.6, 3.2.5 | Labelled simulations; optional cloud labs after Chris's decision on Fabric-verified checks (ACD-014) |
| G-02 | DAX evaluation | 2.3.4, 3.1.4, 3.1.7, 3.2.1, 3.2.2 | Power BI Desktop bridge (WR-889, ACP-30); until then result-prediction questions, clearly labelled as knowledge |
| G-03 | Direct Lake framing and fallback | 3.2.3, 3.2.4 | Simulation built on the existing Direct Lake predictor; optional cloud lab |
| G-04 | KQL execution | 2.3.3 | Waits on the local KQL decision (ACD-016); knowledge and result prediction until then |
| G-05 | OneLake catalog, Real-Time hub, Visual query editor | 2.1.2, 2.3.1 | Step-by-step simulations; optional cloud lab |
