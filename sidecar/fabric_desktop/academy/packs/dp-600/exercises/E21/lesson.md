# Impact of dropping a lakehouse column on views, models and reports

The data team wants to drop the discount column from lh.sales. Before they do, the owners of everything that would break must be told. lineage.json lists every item and the columns it reads from its sources.

## What you'll do

Work out from a lineage graph which views, dataflows, tables, semantic models and reports are affected by dropping one lakehouse column: the items that read that column directly, and everything downstream of them.

## Background

Impact analysis follows lineage downstream from a change. Fabric's lineage view and impact analysis show which items depend on an item, and notify their owners.

Column-level lineage is sharper than item-level lineage. An item that reads lh.sales but not discount isn't affected directly. An item that reads an affected item is affected, however many steps away it is, because what it reads may change or fail. `"*"` means the item reads everything its source produces.

## Steps

1. Start with the items that read the dropped column from lh.sales.
2. Repeatedly add every item that reads an item already affected, until nothing new is added.
3. Write out/impact.json with impacted and safe, each sorted alphabetically (safe leaves out lh.sales itself).

## What this run proves

- Your script ran on this PC and found exactly the items downstream of the dropped column in the lineage file.

## What it doesn't prove

- Fabric's own lineage view and impact analysis, which read the live workspace; this exercise uses a lineage file.
- Notifying the owners, which Fabric's impact analysis can do.

## Microsoft Learn

- [Impact analysis](https://learn.microsoft.com/fabric/governance/impact-analysis)
- [Lineage in Fabric](https://learn.microsoft.com/fabric/governance/lineage)
