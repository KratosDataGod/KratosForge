# T37 Semantic model documentation

Objective 3.1.2 (Implement a star schema for a semantic model). Native local: a document you fill in. Nothing connects to Fabric.

Use it when a model is handed to another team, goes to production, or is endorsed. Keep it in the same Git repository as the model's PBIP folder (see T42), so the document and the model change together.

## 1. Overview

| Field | Value |
| --- | --- |
| Model name | |
| Owner (team, not a person) | |
| Business purpose, in one sentence | |
| Storage mode (Import, DirectQuery, Direct Lake on OneLake, Direct Lake on SQL, composite) | |
| Source items (lakehouse, warehouse, other) | |
| Refresh schedule or framing | |
| Endorsement (none, Promoted, Certified, Master data) | |

## 2. Tables

List each table as a dimension or a fact. A table on the "one" side of a one-to-many relationship is a dimension, and the "many" side is a fact. Avoid tables that are both.

| Table | Type (dimension / fact / bridge) | Grain: one row per | Key column | Source | Rows (approx.) |
| --- | --- | --- | --- | --- | --- |
| | | | | | |

## 3. Relationships

| From (many side) | To (one side) | Cardinality | Cross-filter direction | Active? | Why |
| --- | --- | --- | --- | --- | --- |
| | | | | | |

Explain every inactive relationship (which measures use it) and every both-directions filter (why a single direction isn't enough).

## 4. Measures

| Measure | Display folder | What it answers | Format | Depends on |
| --- | --- | --- | --- | --- |
| | | | | |

## 5. Hierarchies, display folders and perspectives

- Hierarchies (a hierarchy uses columns from one table only):
- Display folders:
- Perspectives, and who each is for:

## 6. Security

- Roles and what each filters (detail goes in T38):
- Object-level security, if any:

## 7. Known limits and decisions

| Decision | Reason | Date |
| --- | --- | --- |
| | | |

## Check before you publish

- Every table is a dimension, a fact or a bridge, and every fact table states its grain.
- Every visible column and measure has a description.
- Columns used only for relationships are hidden.
- Each inactive relationship is named by the measure that uses it.

## Sources

- [Understand star schema and the importance for Power BI](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema)
- [Model relationships in Power BI Desktop](https://learn.microsoft.com/en-us/power-bi/transform-model/desktop-relationships-understand)
