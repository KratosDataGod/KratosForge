# Direct Lake fallback setting: predict each query's path

Corbel Hardware's Inventory model reads a lakehouse through its SQL analytics endpoint. The security team added row-level security and masking at the endpoint, and an engineer exposed open orders through a SQL view. Reports are sometimes slow and nobody knows which queries still use Direct Lake. The BI lead wants each query's path predicted under every fallback setting before choosing one.

## What you'll do

Predict whether each query on a Direct Lake on SQL analytics endpoint model is answered in Direct Lake, falls back to DirectQuery or fails, under each DirectLakeBehavior value, and know why the setting doesn't apply to Direct Lake on OneLake.

## How it runs here

This lab is a simulation of service behaviour, not Fabric. settings.json holds the scenario's facts and the answers you record. Check my work reads it as data against rules taken from the Learn pages below; Run lists every setting so you can see what the checks read. Nothing connects to a service.

## Notes

- **Fallback on SQL.** Direct Lake on SQL analytics endpoint falls back to DirectQuery for a table based on a SQL view that isn't materialized, for tables with SQL row-level security, object-level security or dynamic data masking defined at the endpoint, and when a guardrail is exceeded.
- **DirectLakeBehavior.** *Automatic* (the default) falls back silently. *DirectLakeOnly* makes a query that would fall back fail instead. *DirectQueryOnly* sends every query to DirectQuery. It applies only to Direct Lake on SQL analytics endpoints.
- **Freshness.** A query that falls back reads the source, so it always returns the latest data; Direct Lake queries read the version fixed at the last framing.
- **Direct Lake on OneLake** reads Delta tables in OneLake directly. It never falls back, can't use a non-materialized SQL view and doesn't observe the SQL endpoint's RLS.

## Common mistakes

- Thinking DirectLakeOnly turns a view into a Direct Lake table: the query fails instead.
- Forgetting that masking and object-level security at the endpoint cause fallback too, not only RLS.
- Expecting DirectLakeBehavior to change a Direct Lake on OneLake model.

## What this run proves

- Your predictions match the Direct Lake documentation for each DirectLakeBehavior value: SQL views, SQL endpoint RLS and masking fall back under Automatic, fail under DirectLakeOnly and everything is DirectQuery under DirectQueryOnly, checked against a model on this PC.
- You know that Direct Lake on OneLake never falls back and can't use a SQL view or the endpoint's RLS.

## What it doesn't prove

- That any query ran or fell back: nothing connects to Fabric here.
- Guardrail fallback, which E119 covers, and query performance once a query falls back.

## Sources

- [How Direct Lake works](https://learn.microsoft.com/fabric/fundamentals/direct-lake-how-it-works)
- [Direct Lake overview](https://learn.microsoft.com/fabric/fundamentals/direct-lake-overview)
