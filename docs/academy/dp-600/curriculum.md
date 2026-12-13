# DP-600 curriculum plan

Plan version 1, 2026-12-09. Every id below is **planned**: nothing exists until its files self-test and a review passes. Ids are DP-600 pack ids (`packs/dp-600/exercises/E01` and so on); they do not collide with DP-700's, because exercise ids are per pack.

## Rules every exercise meets

Each exercise ships the 20 parts of the exercise standard: business scenario, learning objectives, objective mapping, minutes, level, prerequisites, execution category, starting data and assets, guided steps, an independent challenge, progressive hints, automated validation, expected results, a full solution, why it works, common mistakes, enterprise practice, performance notes, related templates and official docs. Most already exist as fields of `kratosforge/academy-exercise@1` (scenario, objectives, minutes, mode, class, setup, starter, hints, validation, expected, explanation, remediation, `does_not_verify`); the rest (`challenge`, `mistakes`, `practice`, `performance`, `templates`, `level`) are asked of the Academy program thread as optional schema fields (WR-882 request).

- Validation checks outcomes (result sets, table shape, model definition, DAX results), never "I did it" ticks. Alternative correct answers pass because checks compare results, not text.
- Data is synthetic and seeded (the program's dataset generator, WR-754), so every expected result is reproducible.
- Reset, retry and resume come from the existing Academy workspace (`workspace.py`).
- Grading runs in the existing sandbox, the same way DP-700's does.
- *Extra* marks professional material beyond the exam bullets; it never counts toward exam coverage.

## Execution categories

| Code | Category | Meaning | Pass gives |
| --- | --- | --- | --- |
| NL | Native local | Runs on a local runtime: DuckDB, Python, Polars, Delta Lake, local PySpark API, Git, TMDL and PBIP files | LOCAL VERIFIED |
| LI | Local integration | Runs through an installed external tool: Power BI Desktop's own engine (free, Windows) | EXTERNAL VERIFIED (ACP-08) |
| SIM | Local simulation | A labelled model of service behaviour; never called Fabric execution | SIMULATED |
| CO | Cloud optional | Completes locally; an optional learner-started Fabric check adds authenticity | LOCAL VERIFIED, FABRIC VERIFIED after the check |
| CR | Cloud required | Authentic only in Fabric. No exercise in the default path is CR; those skills are SIM plus an optional cloud lab | — |
| KO | Knowledge | Questions or result prediction; nothing ran | KNOWLEDGE ONLY |

Every LI exercise also has a KO fallback (predict the result, then see the reference result recorded from Power BI Desktop) for learners without Power BI Desktop. The fallback is labelled as knowledge and never as DAX execution.

## 1. Maintain a data analytics solution

| Id | Objective | Exercise | Level | Mode | Category | Adapter |
| --- | --- | --- | --- | --- | --- | --- |
| E01 | 1.1.1 | Least-privilege workspace roles for a sales analytics team | Intermediate | guided | SIM | config_model |
| E02 | 1.1.1 | Find the over-permissioned workspace members | Intermediate | troubleshoot | SIM | config_model |
| E03 | 1.1.2 | Share a semantic model with Build permission, not workspace access | Intermediate | guided | SIM | config_model |
| E04 | 1.1.2 | Report readers see blank visuals: find the missing permission | Advanced | troubleshoot | SIM | config_model |
| E05 | 1.1.3 | Static row-level security roles in TMDL | Beginner | guided | NL | model_lab (new, WR-881) |
| E06 | 1.1.3 | Dynamic RLS with USERPRINCIPALNAME and a security table | Advanced | guided | NL | model_lab (new, WR-881) |
| E07 | 1.1.3 | Object-level security hides a salary column and table | Intermediate | guided | NL | model_lab (new, WR-881) |
| E08 | 1.1.3 | Column-level security in a warehouse with GRANT on a column list | Intermediate | guided | SIM | config_model |
| E09 | 1.1.3 | OneLake security roles on lakehouse folders | Intermediate | guided | SIM | config_model |
| E10 | 1.1.3 | Test RLS as a role: which rows does each person see | Advanced | guided | LI | dax_lab (new, WR-890) |
| E11 | 1.1.3 | Security design matrix for a regional retailer | Expert | challenge | SIM | config_model |
| E12 | 1.1.4 | Apply sensitivity labels and predict downstream inheritance | Intermediate | guided | SIM | config_model |
| E13 | 1.1.5 | Promote, certify or mark as master data: choose for each item | Beginner | guided | SIM | config_model |
| E14 | 1.2.1 | Commit a .pbip project to Git and resolve a TMDL merge conflict | Intermediate | guided | NL | git_lab |
| E15 | 1.2.1 | Branch-out strategy for a team workspace | Advanced | guided | SIM | config_model |
| E16 | 1.2.2 | Save as .pbip, then change a measure in TMDL | Beginner | guided | NL | model_lab (new, WR-881) |
| E17 | 1.2.2 | A .pbip that won't open: fix the definition files | Intermediate | troubleshoot | NL | model_lab (new, WR-881) |
| E18 | 1.2.2 | .gitignore for Power BI projects (cache.abf, localSettings.json) | Beginner | guided | NL | git_lab |
| E19 | 1.2.3 | Deployment rules: parameters and data sources per stage | Intermediate | guided | SIM | config_model |
| E20 | 1.2.3 | A deployment failed: diagnose unpaired and changed items | Advanced | troubleshoot | SIM | config_model |
| E21 | 1.2.4 | Impact of dropping a lakehouse column on views, models and reports | Intermediate | guided | NL | python_lab |
| E22 | 1.2.4 | Plan a breaking change and who to tell | Advanced | challenge | SIM | config_model |
| E23 | 1.2.5 | XMLA read-write: what you can deploy and what breaks Desktop download | Advanced | guided | KO | quiz |
| E24 | 1.2.5 | Write the TMSL refresh command for two partitions | Expert | guided | SIM | config_model |
| E25 | 1.2.6 | Build a .pbids file for a SQL analytics endpoint | Beginner | guided | NL | model_lab (new, WR-881) |
| E26 | 1.2.6 | A .pbit template with parameters, checked file by file | Intermediate | guided | NL | model_lab (new, WR-881) |
| E27 | 1.2.6 | Shared semantic model with thin reports | Intermediate | guided | SIM | config_model |

## 2. Prepare data

| Id | Objective | Exercise | Level | Mode | Category | Adapter |
| --- | --- | --- | --- | --- | --- | --- |
| E28 | 2.1.1 | Authentication and privacy levels for three sources | Intermediate | guided | SIM | config_model |
| E29 | 2.1.1 | Connect to CSV, JSON and tab-separated files on this PC and profile them | Beginner | guided | NL | python_lab |
| E30 | 2.1.1 | Cloud connection, on-premises gateway or VNet gateway? | Beginner | guided | KO | quiz |
| E31 | 2.1.2 | Find the endorsed table in the OneLake catalog before copying | Beginner | guided | SIM | config_model |
| E32 | 2.1.2 | Pick the stream in Real-Time hub | Intermediate | guided | SIM | config_model |
| E33 | 2.1.3 | Shortcut, copy or mirror: decide for five sources | Intermediate | guided | SIM | config_model |
| E34 | 2.1.3 | Incremental load with a high-watermark | Intermediate | guided | NL | duckdb_lab |
| E35 | 2.1.3 | Land files in Delta with schema enforcement | Intermediate | guided | NL | delta_lab |
| E36 | 2.1.4 | Lakehouse, warehouse, eventhouse or semantic model for six workloads | Intermediate | guided | SIM | config_model |
| E37 | 2.1.5 | Eventhouse OneLake availability: what lands and when | Advanced | guided | SIM | config_model |
| E38 | 2.1.5 | Query a semantic model's OneLake export as Delta (a local copy; no Fabric check) | Intermediate | guided | NL | delta_lab |
| E39 | 2.2.1 | A view for the gold sales mart | Beginner | guided | NL | duckdb_lab |
| E40 | 2.2.1 | A reusable table function (inline TVF pattern) | Intermediate | guided | NL | duckdb_lab |
| E41 | 2.2.1 | A stored procedure that upserts a dimension (checks the procedure builds and its signature; the upsert logic isn't graded) | Advanced | guided | NL | sqlproj_lab |
| E42 | 2.2.2 | Derived columns: margin, age band, fiscal period | Beginner | guided | NL | duckdb_lab |
| E43 | 2.2.2 | Date and fiscal calendar table | Intermediate | guided | NL | duckdb_lab |
| E44 | 2.2.2 | Mapping table to enrich product categories | Beginner | guided | NL | duckdb_lab |
| E45 | 2.2.3 | From orders OLTP to a star: declare the grain | Intermediate | guided | NL | duckdb_lab |
| E46 | 2.2.3 | Surrogate keys and the unknown member | Intermediate | guided | NL | duckdb_lab |
| E47 | 2.2.3 | Slowly changing dimension type 2 for customers | Advanced | guided | NL | duckdb_lab |
| E48 | 2.2.3 | Role-playing date dimension: order, ship and due dates | Intermediate | guided | NL | duckdb_lab |
| E49 | 2.2.3 | Bridge table for customers and shared accounts | Advanced | guided | NL | duckdb_lab |
| E50 | 2.2.3 | Conformed product dimension for sales and inventory | Advanced | guided | NL | duckdb_lab |
| E51 | 2.2.3 | Factless fact for promotion coverage | Expert | challenge | NL | duckdb_lab |
| E52 | 2.2.3 | Periodic snapshot fact for inventory | Advanced | guided | NL | duckdb_lab |
| E53 | 2.2.4 | Flatten a snowflaked product hierarchy | Intermediate | guided | NL | duckdb_lab |
| E54 | 2.2.4 | When not to denormalize | Intermediate | guided | KO | quiz |
| E55 | 2.2.5 | Aggregate table at month and store grain | Beginner | guided | NL | duckdb_lab |
| E56 | 2.2.5 | Balances that must not be summed over time | Advanced | guided | NL | duckdb_lab |
| E57 | 2.2.6 | Join fan-out inflates totals: find and fix it | Intermediate | troubleshoot | NL | duckdb_lab |
| E58 | 2.2.6 | Orphan facts: anti-join for referential integrity | Intermediate | guided | NL | duckdb_lab |
| E59 | 2.2.6 | UNION ALL two regional sources with aligned columns | Beginner | guided | NL | duckdb_lab |
| E60 | 2.2.6 | PySpark joins: broadcast a small dimension (checks the joined result; whether Spark broadcast isn't verified) | Advanced | guided | NL | pyspark_lab |
| E61 | 2.2.7 | Profile, then dedupe customers on the business key | Intermediate | guided | NL | duckdb_lab |
| E62 | 2.2.7 | Impute or flag missing values with Polars | Intermediate | guided | NL | python_lab |
| E63 | 2.2.7 | NULLs in aggregates, joins and comparisons | Intermediate | guided | NL | duckdb_lab |
| E64 | 2.2.8 | Convert text dates and decimals with TRY_CAST and a rejects table | Intermediate | guided | NL | duckdb_lab |
| E65 | 2.2.8 | Money totals: float versus decimal | Advanced | guided | NL | duckdb_lab |
| E66 | 2.2.9 | Filter before the join, and prove it in the plan | Intermediate | guided | NL | duckdb_lab |
| E67 | 2.2.9 | Half-open date ranges that never double-count | Beginner | guided | NL | duckdb_lab |
| E68 | 2.3.1 | Read a visual query's steps and predict its result | Beginner | guided | SIM | config_model |
| E69 | 2.3.1 | Rebuild a visual query as SQL | Intermediate | guided | NL | duckdb_lab |
| E70 | 2.3.2 | Top N per group with window functions | Intermediate | guided | NL | duckdb_lab |
| E71 | 2.3.2 | Running totals and year-over-year in SQL | Intermediate | guided | NL | duckdb_lab |
| E72 | 2.3.2 | Subtotals with ROLLUP and GROUPING SETS | Advanced | guided | NL | duckdb_lab |
| E73 | 2.3.2 | Rewrite a slow correlated subquery | Advanced | guided | NL | duckdb_lab |
| E74 | 2.3.3 | KQL: where, summarize and bin over sensor events | Intermediate | guided | KO | quiz |
| E75 | 2.3.3 | KQL: join and choose the right render | Advanced | guided | KO | quiz |
| E76 | 2.3.4 | DAX query: EVALUATE SUMMARIZECOLUMNS | Intermediate | guided | LI | dax_lab (new, WR-890) |
| E77 | 2.3.4 | DAX query: DEFINE MEASURE to test a measure | Intermediate | guided | LI | dax_lab (new, WR-890) |
| E78 | 2.3.4 | DAX query: TOPN and filter tables | Advanced | guided | LI | dax_lab (new, WR-890) |
| E79 | 2.2.7 | Data quality suite reconciled with the source *(extra)* | Advanced | guided | NL | python_lab |
| E80 | 2.1.3 | Delta table maintenance: OPTIMIZE, VACUUM and file sizes *(extra)* | Advanced | guided | NL | delta_lab |
| E81 | 2.1.3 | Incremental MERGE with change data feed *(extra)* | Expert | challenge | NL | delta_lab |

## 3. Implement and manage semantic models

| Id | Objective | Exercise | Level | Mode | Category | Adapter |
| --- | --- | --- | --- | --- | --- | --- |
| E82 | 3.1.1 | Storage mode per table for four scenarios | Intermediate | guided | NL | model_lab (new, WR-881) |
| E83 | 3.1.1 | Dual mode on dimensions in a composite model | Advanced | guided | NL | model_lab (new, WR-881) |
| E84 | 3.1.2 | Build a star model in TMDL: relationships, hidden keys, date table | Beginner | guided | NL | model_lab (new, WR-881) |
| E85 | 3.1.2 | Turn a flat, wide model into a star | Intermediate | troubleshoot | NL | model_lab (new, WR-881) |
| E86 | 3.1.2 | Two fact tables sharing conformed dimensions | Advanced | guided | NL | model_lab (new, WR-881) |
| E87 | 3.1.3 | Cardinality and cross-filter direction | Intermediate | guided | NL | model_lab (new, WR-881) |
| E88 | 3.1.3 | Many-to-many through a bridge table | Advanced | guided | NL | model_lab (new, WR-881) |
| E89 | 3.1.3 | Inactive relationship and USERELATIONSHIP for ship date | Intermediate | guided | LI | dax_lab (new, WR-890) |
| E90 | 3.1.3 | Ambiguous filter paths: find and break them | Advanced | troubleshoot | NL | model_lab (new, WR-881) |
| E91 | 3.1.3 | Many-to-many cardinality versus a bridge: trade-offs | Advanced | guided | NL | model_lab (new, WR-881) |
| E92 | 3.1.4 | Variables that remove repeated work | Beginner | guided | LI | dax_lab (new, WR-890) |
| E93 | 3.1.4 | Iterators: weighted average price with SUMX | Intermediate | guided | LI | dax_lab (new, WR-890) |
| E94 | 3.1.4 | CALCULATE filters and context transition | Advanced | guided | LI | dax_lab (new, WR-890) |
| E95 | 3.1.4 | Time intelligence: YTD, prior year and YoY % | Intermediate | guided | LI | dax_lab (new, WR-890) |
| E96 | 3.1.4 | Window functions: WINDOW, OFFSET and INDEX | Advanced | guided | LI | dax_lab (new, WR-890) |
| E97 | 3.1.4 | Dynamic ranking with RANKX and RANK | Advanced | guided | LI | dax_lab (new, WR-890) |
| E98 | 3.1.4 | Percent of total: ALL, ALLSELECTED, REMOVEFILTERS | Intermediate | guided | LI | dax_lab (new, WR-890) |
| E99 | 3.1.4 | Totals that behave: ISINSCOPE, HASONEVALUE, SELECTEDVALUE | Advanced | guided | LI | dax_lab (new, WR-890) |
| E100 | 3.1.4 | Closing balances (semi-additive) | Advanced | guided | LI | dax_lab (new, WR-890) |
| E101 | 3.1.4 | Wrong totals: the measure that sums averages | Advanced | troubleshoot | LI | dax_lab (new, WR-890) |
| E102 | 3.1.4 | Virtual relationships with TREATAS | Expert | challenge | LI | dax_lab (new, WR-890) |
| E103 | 3.1.4 | Rolling three-month average | Intermediate | guided | LI | dax_lab (new, WR-890) |
| E104 | 3.1.5 | Calculation group for time intelligence | Advanced | guided | NL | model_lab (new, WR-881) |
| E105 | 3.1.5 | Dynamic format strings for currency | Advanced | guided | NL | model_lab (new, WR-881) |
| E106 | 3.1.5 | Field parameters for a measure picker | Intermediate | guided | NL | model_lab (new, WR-881) |
| E107 | 3.1.5 | Two calculation groups and precedence | Expert | challenge | LI | dax_lab (new, WR-890) |
| E108 | 3.1.6 | Large semantic model storage format: when and how | Intermediate | guided | SIM | config_model |
| E109 | 3.1.7 | Composite model: DirectQuery fact, import dimensions, aggregations | Advanced | guided | NL | model_lab (new, WR-881) |
| E110 | 3.1.7 | Composite model over a shared semantic model: limits | Expert | guided | SIM | config_model |
| E111 | 3.2.1 | Read a Performance Analyzer export and pick the fix | Intermediate | guided | NL | python_lab |
| E112 | 3.2.1 | A slow report page: too many visuals, too much cardinality | Intermediate | troubleshoot | SIM | config_model |
| E113 | 3.2.1 | Cut model size: high-cardinality columns and split date-times | Advanced | guided | NL | model_lab (new, WR-881) |
| E114 | 3.2.2 | Filter a column, not a table | Advanced | guided | LI | dax_lab (new, WR-890) |
| E115 | 3.2.2 | Remove repeated evaluation in iterators | Advanced | guided | LI | dax_lab (new, WR-890) |
| E116 | 3.2.2 | Server timings: formula engine versus storage engine | Expert | guided | LI | dax_lab (new, WR-890) |
| E117 | 3.2.3 | Direct Lake fallback setting: predict each query's path | Intermediate | guided | SIM | config_model |
| E118 | 3.2.3 | Framing and refresh: when do new rows appear | Advanced | guided | SIM | config_model |
| E119 | 3.2.3 | Guardrails: will this model fall back on F64? | Advanced | guided | CO | python_lab |
| E120 | 3.2.4 | Direct Lake on OneLake or on the SQL analytics endpoint | Advanced | guided | SIM | config_model |
| E121 | 3.2.5 | Incremental refresh policy in TMDL | Intermediate | guided | NL | model_lab (new, WR-881) |
| E122 | 3.2.5 | Predict the partitions a refresh policy creates | Advanced | guided | SIM | config_model |
| E123 | 3.2.5 | Detect data changes and the real-time partition | Expert | guided | KO | quiz |
| E124 | 3.1.2 | Document the model: descriptions, display folders, hierarchies, perspectives *(extra)* | Intermediate | guided | NL | model_lab (new, WR-881) |
| E125 | 3.1.2 | Best-practice rules on a model, then fix the findings *(extra)* | Advanced | guided | NL | model_lab (new, WR-881) |

## Templates

Templates are delivered as Forge Blocks in the one asset library the Forge Blocks lane builds (WR-850..879), so they show up on professional screens too, not only in Academy. DAX and TMDL templates need block kinds the Forge Blocks engine doesn't have yet; that request goes to the Forge Blocks lane (WR-897).

| Id | Template | Category | Objectives |
| --- | --- | --- | --- |
| T01 | Enterprise sales semantic model | Semantic model | 3.1.2 3.1.3 |
| T02 | Financial reporting semantic model | Semantic model | 3.1.2 3.1.5 |
| T03 | Inventory semantic model (semi-additive) | Semantic model | 3.1.2 3.1.4 |
| T04 | Customer analytics semantic model | Semantic model | 3.1.2 |
| T05 | Manufacturing analytics semantic model | Semantic model | 3.1.2 3.1.7 |
| T06 | HR analytics semantic model | Semantic model | 3.1.2 1.1.3 |
| T07 | Role-playing date dimensions | Semantic model | 3.1.3 |
| T08 | Many-to-many bridge pattern | Semantic model | 3.1.3 |
| T09 | Dynamic RLS configuration | Semantic model | 1.1.3 |
| T10 | Time intelligence calculation group | Semantic model | 3.1.5 |
| T11 | Year-to-date and month-to-date | DAX | 3.1.4 |
| T12 | Prior-period comparisons | DAX | 3.1.4 |
| T13 | Year-over-year growth | DAX | 3.1.4 |
| T14 | Rolling periods | DAX | 3.1.4 |
| T15 | Budget versus actual | DAX | 3.1.4 |
| T16 | Gross margin | DAX | 3.1.4 |
| T17 | Dynamic currency conversion | DAX | 3.1.4 3.1.5 |
| T18 | Customer retention | DAX | 3.1.4 |
| T19 | Inventory balances | DAX | 3.1.4 |
| T20 | Dynamic ranking | DAX | 3.1.4 |
| T21 | Pareto (80/20) analysis | DAX | 3.1.4 |
| T22 | Financial statement lines | DAX | 3.1.4 3.1.5 |
| T23 | Star schema generation | Data preparation | 2.2.3 |
| T24 | Date and fiscal calendar | Data preparation | 2.2.2 |
| T25 | Business key validation | Data preparation | 2.2.7 |
| T26 | Surrogate key generation | Data preparation | 2.2.3 |
| T27 | Slowly changing dimension type 2 | Data preparation | 2.2.3 |
| T28 | Data profiling | Data preparation | 2.2.7 |
| T29 | Data cleansing | Data preparation | 2.2.7 2.2.8 |
| T30 | Duplicate detection | Data preparation | 2.2.7 |
| T31 | Referential integrity validation | Data preparation | 2.2.6 |
| T32 | Incremental load with watermark | Data preparation | 2.1.3 |
| T33 | Fact table validation (grain, keys, totals) | Data preparation | 2.2.3 |
| T34 | Data quality reconciliation | Data preparation | 2.2.7 |
| T35 | Bridge table builder | Data preparation | 2.2.3 |
| T36 | Periodic snapshot fact | Data preparation | 2.2.3 |
| T37 | Semantic model documentation | Governance and deployment | 3.1.2 |
| T38 | Security design matrix | Governance and deployment | 1.1.1 1.1.3 |
| T39 | Workspace architecture | Governance and deployment | 1.1.1 1.2.3 |
| T40 | Deployment validation checklist | Governance and deployment | 1.2.3 |
| T41 | Model best-practice assessment | Governance and deployment | 3.2.1 3.2.2 |
| T42 | Git repository structure for PBIP | Governance and deployment | 1.2.1 1.2.2 |
| T43 | Analytics testing framework (measure tests) | Governance and deployment | 3.1.4 |
| T44 | Data lineage documentation | Governance and deployment | 1.2.4 |
| T45 | .pbids data source file | Governance and deployment | 1.2.6 |
| T46 | Incremental refresh policy | Semantic model | 3.2.5 |
| T47 | Field parameter measure picker | Semantic model | 3.1.5 |
| T48 | Dynamic format strings | Semantic model | 3.1.5 |
| T49 | Composite model with aggregations | Semantic model | 3.1.7 |
| T50 | Direct Lake readiness check | Governance and deployment | 3.2.3 |

## Capstones

Five enterprise projects on synthetic data from the dataset generator. Each one ends with a portfolio the learner keeps (their model, SQL, measures, documentation and a findings report), never answer keys.

| Id | Project | Scope | Main objectives |
| --- | --- | --- | --- |
| C1 | Enterprise retail analytics | Sales, products, customers, stores, inventory and promotions: star schema, DAX, time intelligence, data quality, regional RLS | 2.2.3 2.2.7 3.1.2 3.1.4 1.1.3 |
| C2 | Financial planning and analysis | Actuals, budgets, forecasts, fiscal calendar, org hierarchy, currency: calculation groups, dynamic formats, semi-additive measures | 2.2.2 3.1.4 3.1.5 |
| C3 | Manufacturing and supply chain | Production, inventory, suppliers, quality, shipments: several fact tables, complex relationships, data issues, performance | 2.2.3 3.1.3 3.2.1 3.2.2 |
| C4 | Enterprise governance and deployment | An existing environment with planted faults: security, workspace design, Git, deployment, lineage | 1.1.1 1.1.2 1.1.4 1.2.1 1.2.3 1.2.4 |
| C5 | Rescue a broken semantic model | Wrong relationships, ambiguous paths, slow DAX, wrong totals, high cardinality, security faults, no documentation: diagnose, repair, measure | 3.1.2 3.1.3 3.1.4 3.2.1 3.2.2 1.1.3 |

## Simulated exams

Five full-length practice exams, each 50 questions in 100 minutes, built on the existing exam engine (`exam.py`). Each exam draws from its own pool so the five sets don't overlap; domain weights follow the study guide (about 14 maintain, 24 prepare, 14 semantic models per exam). Timed and untimed modes, review flags, domain scores and remediation links come from the engine. Each exam includes one case study.

These are KratosForge practice exams, written from the public skills list and Microsoft documentation. They are not Microsoft exams, use no leaked or recalled questions, and a KratosForge score never predicts or guarantees a Microsoft result.

## Question bank

792 original questions planned (per-objective counts in the [coverage matrix](coverage.md)). Types: single and multiple choice, matching, ordering, case studies, architecture decisions, code reading (SQL, KQL, DAX, TMDL), DAX result prediction, security scenarios, troubleshooting and performance. Each question carries its answer, why it is right, why each distractor is wrong, objective, difficulty, a Microsoft Learn link and related exercises. Types the exam engine doesn't take yet (matching, ordering, case study) are a request to the Academy program thread.

Duplicate detection: the bank check compares normalised stems and answer sets across DP-600 and DP-700 and fails on near-duplicates.

## AI-ready analytics engineering (enrichment track)

Separate from exam coverage. Five lessons: business entities and metric definitions; descriptions and synonyms in the model; metadata completeness checks (model BPA rules); lineage and trust signals; security for AI consumers. No AI subscription needed; nothing in the track calls an AI service.

