# Composite model over a shared semantic model: limits

Fernhill Outdoor's regional analysts want their own reports on the certified Sales model, with sales targets from an Excel file added beside it. One team plans to build on the regional model, and an analyst wants a personal model on top of that. The BI lead wants every limit known before anyone starts.

## What you'll do

Know what a composite model built on a shared semantic model needs and where it stops: the tenant setting, the permission, chain length, row-level security, relationships across source groups, calculation groups and sources that aren't supported.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the scenario's facts and the answers you record. Check my work reads it as data against rules taken from the Learn pages below; Run lists every setting so you can see what the checks read. Nothing connects to a service.

## Notes

- **DirectQuery for Power BI semantic models.** Making changes to a live-connected model creates a local composite model: the shared model is reached through DirectQuery and your own tables are added locally. The shared model isn't changed.
- **Admin setting.** *Allow DirectQuery connection to Power BI semantic models* (on by default). When it's off, nobody can create these composite models.
- **Permission.** The author needs Build permission on the semantic models used as sources.
- **Chain length.** A composite model can itself be a source, but chains are limited to three models.
- **RLS.** Rules apply on the source on which they're defined and don't apply to other sources in the model. Secure your local tables with their own rules.
- **Source groups.** Items from one DirectQuery source, or all import sources together, form a source group. A relationship across source groups is always limited.
- **Limits.** Calculation groups on remote sources can give undefined query results. Semantic models in My workspace aren't supported as sources.
- **Data movement.** A query can carry values from one source into the query sent to another; Desktop warns about it.

## Common mistakes

- Asking for Read access only: building on a model needs Build.
- Stacking models without counting: the fourth model in a chain isn't supported.
- Assuming the source model's RLS also filters an imported table.
- Expecting a regular relationship between an imported table and a remote table.

## What this run proves

- Your answers match the composite models documentation on the tenant setting, Build permission, the chain limit of three, where RLS applies, limited relationships across source groups, calculation groups on a remote model and My workspace sources, checked against a model on this PC.

## What it doesn't prove

- That a composite model can be built or queried: nothing connects to a service and no DAX runs here.
- Licence combinations for consumers, aggregations and storage modes of the analyst's own tables.

## Sources

- [Use composite models in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-composite-models)
- [Manage storage mode in Power BI Desktop](https://learn.microsoft.com/power-bi/transform-model/desktop-storage-mode)
