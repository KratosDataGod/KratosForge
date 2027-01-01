-- E60 grading data the learner never sees: a new region, two unknown stores, a store moved twice. DuckDB SQL.
CREATE SCHEMA silver;
CREATE TABLE silver.sales AS SELECT * FROM (VALUES
  (11, 40, 3.00::DECIMAL(10,2)), (12, 50, 6.00::DECIMAL(10,2)), (13, 40, 9.00::DECIMAL(10,2)),
  (14, 77, 1.50::DECIMAL(10,2)), (15, 88, 2.25::DECIMAL(10,2)), (16, 60, 4.00::DECIMAL(10,2))
) AS t(sale_id, store_id, amount);
CREATE TABLE silver.dim_store AS SELECT * FROM (VALUES
  (40, 'West', false), (40, 'Central', false), (40, 'South', true), (50, 'West', true), (60, 'Central', true)
) AS t(store_id, region, is_current);
