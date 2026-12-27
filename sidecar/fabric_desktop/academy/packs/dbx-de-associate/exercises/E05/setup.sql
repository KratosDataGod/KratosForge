-- E05 practice data: the change feed in bronze (it keeps about a week of changes), silver as the last
-- run left it, and the watermark that run saved. Deterministic; nothing random.
CREATE SCHEMA bronze;
CREATE SCHEMA silver;
CREATE SCHEMA ops;
CREATE TABLE bronze.order_changes AS SELECT order_id, customer, CAST(amount AS DECIMAL(10,2)) AS amount, status,
  CAST(modified_at AS TIMESTAMP) AS modified_at FROM (VALUES
  (101, 'Avery', 40.00, 'placed',  '2026-03-01 09:00:00'),
  (102, 'Blake', 15.50, 'placed',  '2026-03-02 12:00:00'),
  (103, 'Casey', 99.90, 'placed',  '2026-03-02 15:00:00'),
  (101, 'Avery', 40.00, 'shipped', '2026-03-02 16:30:00'),
  (104, 'Devon', 20.00, 'placed',  '2026-03-03 08:00:00'),
  (104, 'Devon', 25.00, 'placed',  '2026-03-03 09:15:00')
) AS t(order_id, customer, amount, status, modified_at);
CREATE TABLE silver.orders AS SELECT order_id, customer, CAST(amount AS DECIMAL(10,2)) AS amount, status,
  CAST(modified_at AS TIMESTAMP) AS modified_at FROM (VALUES
  (100, 'Ellis', 12.00, 'delivered', '2026-02-20 10:00:00'),
  (101, 'Avery', 40.00, 'placed',    '2026-03-01 09:00:00'),
  (102, 'Blake', 15.50, 'placed',    '2026-03-02 12:00:00')
) AS t(order_id, customer, amount, status, modified_at);
CREATE TABLE ops.watermark AS SELECT 'silver.orders' AS table_name, TIMESTAMP '2026-03-02 12:00:00' AS high_water;
