# DP-600 local execution and feature equivalence

What a learner can do on their own PC with no Fabric subscription, what needs another free tool, what is
a labelled simulation, and what only Fabric shows. Version 1, 2026-12-09. This page is the plan; the
release report (WR-899) re-checks every row on a clean Windows machine before DP-600 leaves Preview.

## Feature equivalence matrix

| Area | On this PC today | Category | What differs from Fabric | Extra software | Objectives |
| --- | --- | --- | --- | --- | --- |
| SQL transforms, views, functions | DuckDB in the Academy sandbox | Native local (compatible dialect) | T-SQL syntax and procedural features, collation, decimal rules; each exercise names the engine and links the differences | None | 2.2.x, 2.3.2 |
| Stored procedures | `.sqlproj` build plus DuckDB for the logic | Native local, partial | Procedures don't execute as T-SQL | None | 2.2.1 |
| Python, Polars, PySpark API | Academy Python and local PySpark adapters | Native local | No Spark executors or shuffles | None | 2.1.3, 2.2.x |
| Delta tables | delta-rs | Native local | No V-Order writer; OPTIMIZE semantics differ in places | None | 2.1.3, 2.1.5 |
| Star schemas, SCD, bridges, snapshots | DuckDB labs on generated data | Native local | None that matter for the concept | None | 2.2.3 |
| Model definitions (TMDL, PBIP, PBIDS, PBIT metadata) | `tmdl.py` reader and writer, model BPA rules | Native local once `model_lab` exists (WR-881) | Checks the definition, not query results | None | 1.1.3, 1.2.2, 1.2.6, 3.1.x, 3.2.5 |
| Git for PBIP projects | Academy `git_lab` | Native local | Workspace Git sync is service behaviour | None (Git ships with KratosForge's lab) | 1.2.1, 1.2.2 |
| DAX queries and measures | Nothing today | Local integration once the bridge exists (WR-889/890) | None: Power BI Desktop runs the real Analysis Services engine | Power BI Desktop (free, Windows) | 2.3.4, 3.1.4, 3.1.5, 3.2.2 |
| RLS "view as role" | Nothing today | Local integration (WR-890) | Real Entra identities only in the service | Power BI Desktop | 1.1.3 |
| Storage modes, composite models | TMDL definitions | Native local (definition); results via Power BI Desktop | Direct Lake can't run in Power BI Desktop against local files | Power BI Desktop for results | 3.1.1, 3.1.7 |
| Direct Lake fallback, framing, guardrails | `model_directlake.py` predictor on local Delta stats | Local simulation | Real framing and fallback happen in the service | None | 3.2.3, 3.2.4 |
| Incremental refresh | Policy authoring in TMDL; deterministic partition calculator | Native local (policy) / Local simulation (partitions) | Partitions are created by the service at refresh | None | 3.2.5 |
| Workspace roles, item permissions, sharing | Settings models (`config_model`) | Local simulation | Real enforcement needs Entra and the service | None | 1.1.1, 1.1.2 |
| OneLake security, warehouse RLS/CLS enforcement | Predicates on DuckDB, settings models | Native local (predicate logic) / Local simulation (enforcement) | Enforcement on every query path only in Fabric | None | 1.1.3 |
| Sensitivity labels, endorsement | Settings models | Local simulation | Label inheritance needs a labelled tenant | None | 1.1.4, 1.1.5 |
| Deployment pipelines, XMLA endpoint | Settings models, TMSL checks | Local simulation | Real deployments and XMLA need a capacity | None | 1.2.3, 1.2.5 |
| Impact analysis | Lineage over the learner's local project (`depgraph.py`) | Native local | Service lineage covers items KratosForge can't see | None | 1.2.4 |
| OneLake catalog, Real-Time hub, Visual query editor | Step models and SQL equivalents | Local simulation | They are Fabric portal screens | None | 2.1.2, 2.3.1 |
| KQL | Nothing | Knowledge until the local KQL decision (ACD-016) | — | Depends on that decision | 2.3.3 |
| Eventhouse and semantic model OneLake integration | Reading exported Delta locally | Local simulation / Cloud optional | The export itself is service behaviour | None | 2.1.5 |
| Large semantic model format | Size estimate from the Direct Lake predictor | Local simulation | A capacity setting | None | 3.1.6 |

## What each learner needs

| Learner setup | Reaches |
| --- | --- |
| KratosForge only (any supported Windows PC, offline) | Every objective at least practised: 69 native local exercises (2 of them with an optional cloud check), 29 simulations, 27 knowledge activities (6 quizzes plus result prediction for the 21 DAX exercises), all questions, exams, and capstones minus the DAX parts |
| Plus Power BI Desktop (free) | Adds the 21 DAX and RLS-as-role exercises as real engine execution, and the DAX parts of capstones C1, C2, C3 and C5 |
| Plus an optional Fabric trial or capacity | Optional cloud labs, after Chris's decision on Fabric-verified checks (ACD-014). Never needed for the default path |

## DAX engine options (input to WR-889)

The resulting design is in [DAX bridge design](dax-bridge-design.md).

Only Analysis Services evaluates DAX. Researched on Microsoft Learn on 2026-12-09:

1. **Power BI Desktop's own engine (recommended).** Power BI Desktop starts a local Analysis Services
   instance on a random port with a GUID database name. The documented
   [external tools interface](https://learn.microsoft.com/power-bi/transform-model/desktop-external-tools)
   hands a registered tool the server and database names, and tools then use the Analysis Services
   client libraries to run DAX queries. Microsoft notes that processing commands against the Desktop
   model are not supported and that metadata writes from outside can cause inconsistencies, so the
   bridge stays **read-only for queries**; model changes go through TMDL files instead.
2. **Power BI Desktop Bridge.** A newer
   [named-pipe JSON-RPC bridge](https://learn.microsoft.com/power-bi/developer/agentic/power-bi-desktop-bridge-overview)
   inside Power BI Desktop can report the open file, open a PBIP and reload it from disk
   (`file.reload/v1`, optionally re-applying the model definition). It has no DAX query method. Paired
   with option 1 it gives a clean loop: Academy writes the learner's TMDL, the bridge reloads it, the
   client library runs the grading query. Administrators can turn it off by policy, so Academy must
   handle "bridge off" with a clear message.
3. **Client library.** DAX queries need ADOMD.NET (`Microsoft.AnalysisServices.AdomdClient`, on NuGet
   with .NET Core support; TCP is Windows only). How KratosForge's Python engine loads it (a small .NET
   helper or Python-to-.NET interop) and whether we redistribute it or use a copy already installed are
   open questions for the design, including a licence check that Chris must confirm.
4. **DAX Studio and Tabular Editor.** Both register as Power BI Desktop external tools. KratosForge can
   point learners to them and open them for diagnostics (server timings, VertiPaq statistics), but
   doesn't embed them. Licences differ (Tabular Editor 2 is open source, Tabular Editor 3 is
   commercial); Academy never requires a paid tool.
5. **Not an option:** treating the OSSIE DAX-to-SQL translator's output as DAX evaluation. It may be
   shown as "the SQL equivalent", never as a DAX result.

Without Power BI Desktop, DAX exercises fall back to result prediction: the learner predicts the result,
then sees a reference result recorded from Power BI Desktop. That is labelled knowledge, not execution.
