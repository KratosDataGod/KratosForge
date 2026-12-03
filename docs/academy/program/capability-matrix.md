# Local execution and simulation capability matrix

Every Academy activity says how it runs. Learners see the label on the activity card, on the result and
in the readiness report. The label is about **what ran**, not about how hard the activity is.

## The five execution categories, and how they map to today's classes

Academy already labels every exercise with a verification class
([architecture](../architecture.md#verification-classes)). The master prompt's five categories describe
the execution; the class describes what a pass proves. They map like this:

| Execution category | Meaning | Verification class a pass gives | Today |
| --- | --- | --- | --- |
| **Native local** | The real technology runs on this PC: Python, Delta Lake through delta-rs, Git, file formats such as TMDL, PBIR and .sqlproj, DuckDB used as DuckDB | LOCAL VERIFIED | Exists |
| **Compatible local** | A different engine with documented differences runs the work: DuckDB for Spark SQL and T-SQL patterns, the local PySpark API for PySpark | LOCAL VERIFIED, with the engine named and a link to the differences | Exists (engine label and parity note on each exercise) |
| **Educational simulation** | A local model of service behaviour: settings, roles, deployment pipelines, capacity, eventstreams | SIMULATED | Exists (`config_model`, `pipeline_lab` mocks) |
| **External application** | A locally installed Microsoft application does the work, such as Power BI Desktop, and Academy inspects the result | EXTERNAL VERIFIED (new) | **Missing** (story ACP-30) |
| **Cloud validation** | Only a real Fabric workspace shows the behaviour. Always optional and started by the learner | FABRIC VERIFIED | Designed (ACD-014), waits on Chris |
| (Knowledge) | Questions only; nothing ran | KNOWLEDGE ONLY | Exists |

Rules that don't change:

- A compatible or simulated pass never says Fabric Spark, Fabric Warehouse, Fabric SQL or SQL analytics
  endpoint. The registry already refuses those names (`PLATFORMS[...]["engines"]`).
- Cloud validation is never needed for ordinary offline training, and never starts without the learner
  choosing it. Inside this project, any such run also needs Chris's run approval and the
  `kf_tenant_test` workspace only.
- An objective that only the platform can show stays "practised", not "shown", until a cloud
  validation pass, and readiness says so.

## Differences learners must be told about

| Area | What runs locally | Category | Behaviour that differs from Fabric | Where taught |
| --- | --- | --- | --- | --- |
| SQL dialects | DuckDB; Spark SQL and a T-SQL subset translated by sqlglot | Compatible | Type rules, decimal rounding (KUDP run: 9 of 10 queries matched Fabric Spark, decimal division differed), collation, error numbers, T-SQL procedural features | Engine note on every SQL exercise; T-SQL error exercises labelled |
| Spark | Local PySpark API over DuckDB | Compatible | No executors, partitions, shuffles, AQE, caching or Spark UI; performance exercises measure on this PC and never claim Spark timings | `does_not_verify` on every PySpark exercise |
| Delta Lake | delta-rs | Native | V-Order, Fabric table maintenance UI and some writer features are Fabric only | Delta exercises; optimize objectives say what V-Order adds |
| Structured streaming | `availableNow` with checkpoints | Compatible | No continuous trigger, no event hub source | Streaming exercises |
| Pipelines | Local runner with local adapters and mocks | Simulation (native for expressions and dependency logic) | Copy activity, connectors, gateways, retries against real services | Pipeline exercises name mocked activities |
| Dataflows Gen2 | Definitions read only; no M engine | Simulation | No Power Query evaluation | Knowledge and settings-model exercises |
| DAX | None locally; Power BI Desktop where installed | External application, or knowledge | Only Analysis Services evaluates DAX. The OSSIE DAX-to-SQL translator covers a subset and is never presented as DAX evaluation | PL-300 and DP-600 DAX activities |
| Semantic models | TMDL read and write, best-practice rules, relationship and RLS definitions | Native (definitions) | Query results, refresh, storage mode behaviour need Power BI Desktop or the service | DP-600 model design |
| Direct Lake | Existing fallback predictor and guardrail checks | Simulation | Real fallback, framing and refresh are service behaviour | DP-600 Direct Lake objectives; cloud validation optional |
| Fabric security | Settings models for workspace roles, item permissions, RLS, CLS, OLS, masking, labels | Simulation (RLS and masking predicates can run natively on DuckDB as SQL logic) | Entra groups, OneLake security enforcement, label inheritance | Security objectives (shared DP-700 and DP-600) |
| Workspace administration | Settings models | Simulation | Tenant and capacity admin settings | Workspace settings objectives |
| Deployment pipelines | Settings and stage-diff model; Git and .sqlproj are native | Simulation (Git native) | Deployment rules, autobinding, service-side compare | Lifecycle objectives |
| Capacity management | Existing capacity and cost estimators, labelled estimates | Simulation | CU smoothing, throttling, bursting | Optimization objectives; capacity playground scenario |
| Real-Time Intelligence | No local KQL engine; eventstream topology model | Simulation or knowledge until the KQL decision | Everything KQL evaluates | Streaming, KQL objectives |
| Cloud orchestration | Schedules and event triggers as models | Simulation | Real trigger delivery and timing | Orchestration objectives |
| Power Query (M) | None locally | External application, or simulation over saved .pbip steps | Query folding, privacy levels, gateway | PL-300 prepare-the-data |
| Reports | PBIR definitions read and checked | Native (files) | Rendering, interactions, performance analyzer | PL-300 report design |

## By certification (planned shares)

| Path | Native or compatible | Simulation | External application | Cloud validation (optional) | Knowledge only |
| --- | --- | --- | --- | --- | --- |
| DP-700 (built, by exercise) | 44 (43%) | 46 (45%) | 0 | 0 (36 objectives would gain it) | 12 (12%) |
| DP-600 (plan, by objective) | about 40% | about 30% | about 20% | Direct Lake, XMLA | about 10% |
| PL-300 (plan, by objective) | about 20% | about 20% | about 45% | Service features | about 15% |
| DP-900 (plan, by objective) | about 25% | 0 | 0 | 0 | about 75% |

The plan shares are estimates for scoping and will be replaced by counts as content is built.
