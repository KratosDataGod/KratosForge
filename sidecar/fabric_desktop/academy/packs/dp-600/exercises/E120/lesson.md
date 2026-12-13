# Direct Lake on OneLake or on the SQL analytics endpoint

Bramblewood Health is moving five reporting models to Direct Lake. One spans a lakehouse, a warehouse and an Excel table; one depends on a SQL view; one must respect row-level security defined at the SQL endpoint; one needs a calculated table; and one wants a hybrid table. The architect wants a flavour for each, or a clear no.

## What you'll do

Choose Direct Lake on OneLake or Direct Lake on SQL analytics endpoint for each of five models from their sources, security and modelling needs, and say which can fall back to DirectQuery.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the scenario's facts and the answers you record. Check my work reads it as data against rules taken from the Learn pages below; Run lists every setting so you can see what the checks read. Nothing connects to a service.

## Notes

- **Direct Lake on OneLake** reads Delta tables in OneLake, from one or more Fabric items, natively or through shortcuts. It can be part of a composite model with Import tables, and it never falls back to DirectQuery.
- **Direct Lake on SQL analytics endpoint** uses the endpoint to find tables and check permissions. It can't mix with other storage modes in the same model, and it falls back to DirectQuery for non-materialized SQL views, endpoint RLS, OLS or masking, and exceeded guardrails.
- **Compare storage mode capabilities** (Direct Lake overview): calculated tables OneLake yes (preview), SQL no; calculated columns OneLake user context only (preview), SQL no; hybrid tables and model table partitions no on both; semantic model RLS yes on both, with a fixed identity recommended.
- **Guardrails on OneLake.** When a table exceeds a guardrail, refresh fails and the model can't be queried until the tables are optimized or reduced.
- **Licensing.** Both flavours need a Fabric capacity SKU.

## Common mistakes

- Choosing SQL endpoint for a model that needs an Import table: it can't be composite.
- Expecting Direct Lake on OneLake to fall back to DirectQuery the way SQL does.
- Planning a hybrid table on Direct Lake: partition the Delta table instead, or use Import.

## What this run proves

- Your choices match the Direct Lake overview's comparison: OneLake for several items, Import tables and calculated tables; SQL endpoint for SQL views and endpoint RLS, with fallback; neither for hybrid tables and model partitions, checked against a model on this PC.
- You know Direct Lake needs a Fabric capacity and what a guardrail breach does on OneLake.

## What it doesn't prove

- That any model was built or queried: nothing connects to Fabric here.
- OneLake security and semantic model RLS designs, and the preview status of calculated tables on OneLake, which can change.

## Sources

- [Direct Lake overview](https://learn.microsoft.com/fabric/fundamentals/direct-lake-overview)
- [How Direct Lake works](https://learn.microsoft.com/fabric/fundamentals/direct-lake-how-it-works)
