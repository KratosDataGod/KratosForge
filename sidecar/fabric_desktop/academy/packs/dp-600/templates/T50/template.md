# T50 Direct Lake readiness check

Objective 3.2.3 (Configure Direct Lake, including default fallback and refresh behavior). Native local: a checklist. In KratosForge, the Direct Lake check on the Semantic model tab reads each table's Parquet files, row groups and rows from its Delta log and file footers, and compares them with the guardrails for the SKU you pick. A real framing run or fallback needs Fabric (Cloud required).

Model: ________ Direct Lake on OneLake / Direct Lake on SQL analytics endpoint (circle one) Capacity SKU: ________

## 1. Guardrails per table

The limits per table, from the Direct Lake overview (read 2026-12-20):

| Fabric SKU | Parquet files per table | Row groups per table | Rows per table (millions) | Max model size on disk/OneLake (GB) |
| --- | --- | --- | --- | --- |
| F2, F4, F8 | 1,000 | 1,000 | 300 | 10 |
| F16 | 1,000 | 1,000 | 300 | 20 |
| F32 | 1,000 | 1,000 | 300 | 40 |
| F64 / P1 | 5,000 | 5,000 | 1,500 | Unlimited |
| F128 / P2 | 5,000 | 5,000 | 3,000 | Unlimited |
| F256 / P3 | 5,000 | 5,000 | 6,000 | Unlimited |
| F512 / P4 | 10,000 | 10,000 | 12,000 | Unlimited |
| F1024 and up / P5 | 10,000 | 10,000 | 24,000 | Unlimited |

Check the overview page again before you rely on a number, because limits can change.

| Table | Parquet files | Row groups | Rows | Within limits for the SKU? |
| --- | --- | --- | --- | --- |
| | | | | |

A single table over any limit affects the whole model. What happens then depends on the flavor:
- Direct Lake on OneLake: refresh fails and the model can't be queried until the tables are optimized within the limits. It never falls back to DirectQuery.
- Direct Lake on SQL: queries fall back to DirectQuery if fallback is allowed, and refresh succeeds with a warning and queries are slower.

Fix first with OPTIMIZE and VACUUM on the Delta table to cut files and row groups. Move to a larger SKU only if it still doesn't fit.

## 2. Other fallback causes (Direct Lake on SQL only)

- [ ] No table in the model has RLS, OLS or dynamic data masking defined at the SQL analytics endpoint (move security into the semantic model instead).
- [ ] No table is based on a SQL view (materialize the view as a Delta table).
- [ ] DirectLakeBehavior is set on purpose: Automatic (fallback allowed), DirectLakeOnly or DirectQueryOnly. The setting applies only to Direct Lake on SQL.

## 3. Framing and refresh

- [ ] The model was refreshed (framed) after the Delta tables were created or changed.
- [ ] Tables added through TOM or TMSL were refreshed before anyone queries them.
- [ ] The refresh schedule or automatic updates fit how often the tables load.

## 4. Layout habits

- [ ] Row groups are generally between 1 million and 16 million rows.
- [ ] Partition columns have low cardinality (fewer than about 100 to 200 distinct values).
- [ ] Streaming or frequent small loads are followed by regular OPTIMIZE.

## Sources

- [Direct Lake overview: Fabric capacity requirements](https://learn.microsoft.com/en-us/fabric/fundamentals/direct-lake-overview)
- [How Direct Lake works: DirectQuery fallback](https://learn.microsoft.com/en-us/fabric/fundamentals/direct-lake-how-it-works)
- [Understand Direct Lake query performance](https://learn.microsoft.com/en-us/fabric/fundamentals/direct-lake-understand-storage)
- [Cross-workload table maintenance and optimization](https://learn.microsoft.com/en-us/fabric/fundamentals/table-maintenance-optimization)
