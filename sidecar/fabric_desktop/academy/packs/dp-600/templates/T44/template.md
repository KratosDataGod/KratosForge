# T44 Data lineage documentation

Objective 1.2.4 (impact analysis of downstream dependencies from lakehouses, warehouses, dataflows and semantic models). Native local: a document you fill in. In KratosForge, the lineage and impact view can list the dependencies it finds in this PC's project to start the tables below. Fabric's own lineage view and impact analysis stay the record for what's in the service.

## 1. Item chain

One row per item, upstream first.

| Item | Type (lakehouse, warehouse, dataflow, pipeline, notebook, semantic model, report) | Workspace | Reads from | Feeds | Owner (team) |
| --- | --- | --- | --- | --- | --- |
| | | | | | |

## 2. Column-level notes (key columns only)

| Target column | Source column(s) | Transformation | Where it happens |
| --- | --- | --- | --- |
| | | | |

## 3. Impact analysis for a planned change

Change: ________ on item ________ (date ________)

| Downstream item (or Limited access) | Workspace | How it's affected | Contacts notified | Notified on |
| --- | --- | --- | --- | --- |
| | | | | |

Before changing an upstream item, open impact analysis on it in Fabric (from its card in lineage view, or Lineage on its details page). It needs write permission on the item. Choose All downstream items rather than Child items to see the whole chain; for a data source only direct children show, so run it again on each child. Items you can't access appear as Limited access. Notify contacts emails the contact lists of every affected workspace.

## 4. External sources

| Source system | Connection (gateway, cloud connection, shortcut, mirroring) | Owner |
| --- | --- | --- |
| | | |

## Sources

- [Impact analysis](https://learn.microsoft.com/en-us/fabric/governance/impact-analysis)
- [Lineage in Fabric](https://learn.microsoft.com/en-us/fabric/governance/lineage)
