# Certification catalog and objective coverage

Every entry was checked against Microsoft Learn on **2026-12-03**. A path is published only after its
objectives are entered in a registry, word for word, with the study guide's date and a snapshot hash
(the same rule DP-700 follows today). The weekly study guide check (ACD-020) then watches each one.

Estimated hours are KratosForge's own planning estimates for someone with the stated prerequisites.
Microsoft does not publish study hours, and these are not Microsoft figures.

## Catalog

| Id | Official name | Credential | Skills measured as of | Status on 2026-12-03 | Renewal | KratosForge status |
| --- | --- | --- | --- | --- | --- | --- |
| DP-700 | Implementing Data Engineering Solutions Using Microsoft Fabric | Microsoft Certified: Fabric Data Engineer Associate | Study guide in registry 2026-10-30; live page matches its 49 objectives | Active | Yearly, free online assessment | Preview path: registry, 102 exercises (all live since 2026-12-09), 574 questions, 8 cases, 3 capstones |
| DP-600 | Implementing Analytics Solutions Using Microsoft Fabric | Microsoft Certified: Fabric Analytics Engineer Associate | October 19, 2026 | Active | Yearly, free online assessment | Planned: [coverage matrix and plan](../dp-600/README.md) |
| PL-300 | Microsoft Power BI Data Analyst | Microsoft Certified: Power BI Data Analyst Associate | April 20, 2026 | Active | Yearly, free online assessment | Not started. Needs Power BI Desktop for most hands-on work |
| DP-900 | Microsoft Azure Data Fundamentals | Microsoft Certified: Azure Data Fundamentals | July 21, 2026 | Active | Fundamentals certifications don't expire | Not started. Mostly concepts; reuses Learn modules |
| APL-3008 | Implement a Real-Time Intelligence solution with Microsoft Fabric | Microsoft Applied Skills | Study guide current | Active | n/a | Not started. Needs a KQL decision (ACD-016) |
| APL-3009 | Implement a lakehouse in Microsoft Fabric | Microsoft Applied Skills | n/a | **Retired** | n/a | Do not build. Its tasks are covered by DP-700 content |
| APL-3010 | Implement a data warehouse in Microsoft Fabric | Microsoft Applied Skills | n/a | **Retired** | n/a | Do not build. Its tasks are covered by DP-700 content |

Sources:
[DP-700 study guide](https://learn.microsoft.com/credentials/certifications/resources/study-guides/dp-700),
[DP-600 study guide](https://learn.microsoft.com/credentials/certifications/resources/study-guides/dp-600),
[PL-300 study guide](https://learn.microsoft.com/credentials/certifications/resources/study-guides/pl-300),
[DP-900 study guide](https://learn.microsoft.com/credentials/certifications/resources/study-guides/dp-900),
[APL-3008 study guide](https://learn.microsoft.com/credentials/applied-skills/resources/study-guides/apl-3008),
[APL-3009](https://learn.microsoft.com/credentials/applied-skills/resources/study-guides/apl-3009),
[APL-3010](https://learn.microsoft.com/credentials/applied-skills/resources/study-guides/apl-3010),
[renewal](https://learn.microsoft.com/credentials/certifications/renew-your-microsoft-certification).

## What each registry entry keeps

The `kratosforge/academy-certification@1` schema already holds the identifier, name, vendor, study
guide version, source URL, snapshot hash, reviewed date, domains with weight ranges, skill areas and
objectives, and per objective: competency, platform requirement, best local class, exercises,
capstones, lessons, planned questions, validators, documentation links, gap records and status.

To meet the master prompt it gains optional fields, keeping the schema at `@1` so existing packs load unchanged (story ACP-02):

| Field | Why |
| --- | --- |
| `credential` | The certification's name, separate from the exam's |
| `credential_type` | certification, applied_skills, fundamentals |
| `lifecycle` | active, retiring (with date), retired, replaced_by |
| `renewal` | yearly assessment, none |
| `verified_on` | The last day a person checked the live page (separate from `reviewed`, the last content review) |
| `prerequisites` | Other packs or Learn modules recommended first |
| `sequence` | Recommended order of skill areas for a first-time learner |
| `hours_estimate` | Low and high estimates, labelled as estimates |
| `shared_objectives` | Objectives that are the same competency in another pack (see below) |

## Overlap: learn it once

Several objectives use the same words in more than one study guide. They become one competency with
one set of exercises, and evidence earned in one path counts in the other. The registry links them;
readiness shows them in both paths.

| Competency | DP-700 | DP-600 | PL-300 |
| --- | --- | --- | --- |
| Workspace-level access controls | 1.3.1 | Maintain › security 1 | Secure and govern › assign workspace roles (narrower) |
| Item-level access controls | 1.3.2 | Maintain › security 2 | Configure item-level access |
| Row, column, object and file-level access | 1.3.3 | Maintain › security 3 | Implement RLS roles (RLS only) |
| Sensitivity labels | 1.3.5 | Maintain › security 4 | Apply sensitivity labels |
| Endorse items | 1.3.6 | Maintain › security 5 | Promote or certify content |
| Version control | 1.2.1 | Lifecycle › configure version control | |
| Deployment pipelines | 1.2.3 | Lifecycle › deployment pipelines | |
| Choose a data store | 2.2.1 | Get data › choose between data stores | |
| Denormalize data | 2.2.7 | Transform › denormalize | |
| Group and aggregate | 2.2.8 | Transform › aggregate | Group and aggregate rows |
| Duplicates, missing values | 2.2.9 | Transform › duplicates, missing data, nulls | Resolve inconsistencies and nulls |
| Star schema / dimensional model | 2.1.2 | Transform › star schema; semantic star schema | Create fact and dimension tables |
| KQL querying | 2.2.6, 2.3.4 | Query › KQL | |

## Coverage matrix

### DP-700 (49 objectives)

Every objective has at least one exercise and at least 10 questions. Per-objective detail lives in
[DP-700 coverage](../dp-700-coverage.md) and in the registry. Gaps that remain:

| Gap | Objectives | State |
| --- | --- | --- |
| Only one exercise | 3.2.5 Identify and resolve eventstream errors | Second exercise needed (Academy follow-ups) |
| Can't reach platform verified | 36 `fabric_required` objectives | Waits for Chris's decision on Fabric-verified checks (ACD-014) |
| No local KQL execution | 2.2.6 (KQL part), 2.3.4, 3.2.4, 3.3.4 | Simulated or knowledge only until the KQL decision (ACD-016) |
| Drafts not published | 99 exercises | Academy follow-ups publish batches |

### DP-600 (41 objectives as of October 19, 2026)

| Domain (weight) | Skill area | Objectives | Reuse from DP-700 | Local fit |
| --- | --- | --- | --- | --- |
| Maintain a data analytics solution (25–30%) | Implement security and governance | 5 | All 5 (shared) | Simulated settings models |
| | Maintain the analytics development lifecycle | 6 | Version control, deployment pipelines | .pbip, .pbit, .pbids, impact analysis: native local (files); XMLA deploy: cloud validation |
| Prepare data (45–50%) | Get data | 5 | Choose a data store | Data connection: native; OneLake catalog, Real-Time hub, Eventhouse OneLake integration: simulation |
| | Transform data | 9 | Denormalize, aggregate, duplicates, star schema | Views, functions, procedures: compatible (DuckDB vs T-SQL, documented differences) |
| | Query and analyze data | 4 | KQL | SQL: compatible; KQL: per ACD-016; DAX: Power BI Desktop; Visual query editor: simulation |
| Implement and manage semantic models (25–30%) | Design and build semantic models | 7 | none | TMDL model checks: native (KratosForge reads TMDL); DAX results: Power BI Desktop; storage modes and composite models: simulation plus Power BI Desktop |
| | Optimize enterprise-scale semantic models | 5 | Direct Lake fallback checks exist | Direct Lake: simulation using existing checks, cloud validation for real behaviour |

New content needed before the path is usable: about 25 exercises (12 shared with DP-700 already exist),
a question bank of at least 10 per objective, 2 case studies, 1 capstone.

### PL-300 (78 objectives as of April 20, 2026)

| Domain (weight) | Objectives | Local fit |
| --- | --- | --- |
| Prepare the data (25–30%) | 17 | Profiling, cleaning and shaping concepts: compatible in SQL and Python. **Power Query (M) itself:** Power BI Desktop, or a labelled simulation that checks the applied steps in a saved .pbip |
| Model the data (25–30%) | 16 | Model design: TMDL checks are native. **DAX measures, CALCULATE, time intelligence:** Power BI Desktop through its external tools interface, or knowledge only |
| Visualize and analyze the data (25–30%) | 30 | Report design rules: PBIR artifact inspection (native, files). Copilot objectives (3): knowledge only, since Academy never requires AI. Visuals, bookmarks, drillthrough: Power BI Desktop with artifact checks |
| Manage and secure Power BI (15–20%) | 15 | Service-only (apps, subscriptions, gateways, scheduled refresh): simulation or cloud validation. RLS roles: TMDL checks native, effective filtering: Power BI Desktop |

PL-300 is the path where the local story is weakest. It should start only after the Power BI Desktop
integration design (story ACP-30) is approved, so learners aren't handed a path most of which they can't
practise.

### DP-900 (30 objectives as of July 21, 2026)

Mostly describe-and-identify objectives. Fits knowledge checks, short SQL labs on the existing Learn
DuckDB runner (relational concepts, SQL statements, normalization), and the multi-industry datasets.
Azure service objectives (Blob, Files, Table storage, Cosmos DB, Azure SQL family) are knowledge only.
Low build cost, high value for beginners and career changers.

### APL-3008 Real-Time Intelligence (Applied Skills)

Nearly every task needs KQL and Eventstream behaviour. Build only after Chris decides on the local KQL
option (ACD-016); until then it is listed in the catalog as "planned, needs KQL".

## Recommended order

1. **Finish DP-700** (the eventstream second exercise, KQL decision; all exercises are live since 2026-12-09).
2. **DP-600**, because 12 of its 41 objectives already have exercises and the semantic model tools
   (TMDL, best-practice rules, Direct Lake checks) already exist.
3. **DP-900**, cheap and good for beginners, mostly reusing Learn.
4. **PL-300**, after the Power BI Desktop integration design is approved.
5. **APL-3008**, after the KQL decision.
