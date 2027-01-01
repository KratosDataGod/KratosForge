-- E06 grading context the learner never sees: another source system and run id, so values copied from
-- the practice context fail. The files are the same.
CREATE SCHEMA ops;
CREATE SCHEMA bronze;
CREATE TABLE ops.load_context AS SELECT 'pos-us' AS source_system, 'run-20260415-07' AS load_id;
