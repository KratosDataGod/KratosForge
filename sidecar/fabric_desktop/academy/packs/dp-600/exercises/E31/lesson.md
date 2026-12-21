# Find the endorsed table in the OneLake catalog before copying

Kestrel Outdoor's analyst is starting a churn report. A teammate offers a customers table from their scratch workspace, and searching for 'customer' finds three lakehouses and a finance model. Before copying anything, the analyst checks the OneLake catalog for the table the Sales domain stands behind.

## What you'll do

Choose the Explore filter and domain, say how endorsed items are ordered, pick the item and table to build on, and decide what happens with a model you can't open.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the scenario's facts and the answers you record. Check my work reads it as data against rules taken from the Learn pages below; Run lists every setting so you can see what the checks read. Nothing connects to a service.

## Notes

- OneLake catalog opens on the Explore tab: an items list with an item details view beside it, so you can browse metadata, lineage and permissions without losing your place (OneLake catalog overview, Explore page).
- Explore lists the items you have access to or can request access to. It also lists semantic models configured as discoverable even when you have no access, so you can request access.
- Filters: All items, My items, Endorsed items (certified items first, then promoted) and Favorites; an item type category selector; tags when your organization enables them; workspaces; and a domain selector that shows only workspaces and items in the selected domain.
- Promoted means the item's creators think it's ready for sharing and reuse; Certified means an organization-authorized reviewer certified that it meets the organization's quality standards and can be regarded as reliable and authoritative (endorsement overview).
- To browse an item's objects, such as a lakehouse's tables, you need Read or higher permission on the item; select a table to see its columns.

## Common mistakes

- Building on the first table whose name matches: a private scratch copy has no endorsement and nobody owns its quality.
- Taking a promoted item when a certified one exists for the same data: in the Endorsed items list, certified comes first for a reason.
- Searching every workspace instead of selecting the domain that owns the data.
- Assuming you can't see an item you have no access to: a discoverable semantic model is listed so you can request access.
- Copying data you found to your own workspace instead of using the endorsed source.

## What this run proves

- You narrow Explore with the Endorsed items filter and the domain selector, pick the certified table, and know how a discoverable item and object browsing behave, as the OneLake catalog pages describe, checked against a model on this PC.

## What it doesn't prove

- That you can find items in a real tenant's catalog: no catalog is read here, and the items list is synthetic.
- How endorsement is granted, and who may certify: that's endorsement work (objective 1.1.5).
- Tags, favorites, lineage and the item details view beyond what the notes say.

## Sources

- [OneLake catalog overview](https://learn.microsoft.com/en-us/fabric/governance/onelake-catalog-overview)
- [Discover and explore Fabric items in the OneLake catalog](https://learn.microsoft.com/en-us/fabric/governance/onelake-catalog-explore)
- [Endorsement overview](https://learn.microsoft.com/en-us/fabric/governance/endorsement-overview)
