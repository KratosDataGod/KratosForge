# Auto Loader schema evolution: add columns, rescue, fail, none

Four bronze streams use Auto Loader with no schema evolution mode set, and each team expects something different when a source adds a field: one wants new columns, one wants the stream to stop, one wants the extra data kept aside, and one wants it dropped. Set each stream's mode from its needs and predict what happens when a new field arrives.

## What you'll do

Use Auto Loader with schema enforcement and schema evolution in batch mode to land data into Unity Catalog-governed tables. You choose a schema evolution mode for four feeds with different contracts, and predict what each does when a new column arrives.

## Notes

- cloudFiles.schemaEvolutionMode decides what happens when Auto Loader meets a new column.
- addNewColumns: the stream fails with UnknownFieldException after Auto Loader adds the new columns to the schema. Restarting resumes with the updated schema.
- rescue: Auto Loader never evolves the schema, and the stream doesn't fail because of schema changes. Unexpected data goes to the rescued data column.
- failOnNewColumns: the stream fails and doesn't restart unless you update the provided schema or remove the offending data file.
- none: the schema doesn't evolve, new columns are ignored, and data isn't rescued unless the rescuedDataColumn option is set.
- addNewColumns is the default when you don't provide a schema; none is the default when you do.
- There is also addNewColumnsWithTypeWidening, which widens supported types such as int to long. This exercise doesn't use it.
- Databricks recommends running an Auto Loader stream in a Lakeflow job so it restarts automatically after a schema change.

## What this run proves

- Your four streams use addNewColumns, failOnNewColumns, rescue and none where each feed's needs call for them, the sensors stream keeps no rescued data, and your predictions of the defaults and of each mode's behaviour match the Auto Loader schema docs, checked against a model on this PC.

## What it doesn't prove

- That the streams run or evolve: no Databricks cluster is used, Auto Loader doesn't run on this PC, and no files are read.
- addNewColumnsWithTypeWidening, schema hints and type changes.
- How the Delta table accepts new columns on the write side.
