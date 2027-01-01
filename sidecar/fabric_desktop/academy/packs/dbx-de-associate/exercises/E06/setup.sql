-- E06 practice data: the job's run context, as a Databricks job would pass it in parameters. The order
-- files themselves are in Files/landing/orders. Deterministic; nothing random.
CREATE SCHEMA ops;
CREATE SCHEMA bronze;
CREATE TABLE ops.load_context AS SELECT 'pos-eu' AS source_system, 'run-20260302-01' AS load_id;
