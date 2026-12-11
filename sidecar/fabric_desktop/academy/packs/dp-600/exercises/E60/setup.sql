-- E60 practice data: sales and a small store dimension that keeps history. DuckDB SQL; fixed values.
CREATE SCHEMA silver;
CREATE TABLE silver.sales AS SELECT * FROM (VALUES
  (1, 10, 20.00::DECIMAL(10,2)), (2, 10, 15.00::DECIMAL(10,2)), (3, 20, 40.00::DECIMAL(10,2)),
  (4, 30, 12.50::DECIMAL(10,2)), (5, 20, 7.50::DECIMAL(10,2)), (6, 99, 9.00::DECIMAL(10,2)),
  (7, 30, 5.00::DECIMAL(10,2))
) AS t(sale_id, store_id, amount);
CREATE TABLE silver.dim_store AS SELECT * FROM (VALUES
  (10, 'North', true), (20, 'South', false), (20, 'East', true), (30, 'North', true)
) AS t(store_id, region, is_current);
