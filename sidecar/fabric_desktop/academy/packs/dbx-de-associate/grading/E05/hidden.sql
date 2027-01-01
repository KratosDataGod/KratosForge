-- E05 grading data the learner never sees: other ids and times, a change exactly at the watermark that
-- is already loaded, three changes to one order in the batch, and an old order bronze no longer keeps.
CREATE SCHEMA bronze;
CREATE SCHEMA silver;
CREATE SCHEMA ops;
CREATE TABLE bronze.order_changes AS SELECT order_id, customer, CAST(amount AS DECIMAL(10,2)) AS amount, status,
  CAST(modified_at AS TIMESTAMP) AS modified_at FROM (VALUES
  (7, 'Quinn', 5.00,  'placed',    '2026-05-10 08:00:00'),
  (8, 'Rowan', 7.25,  'placed',    '2026-05-10 09:00:00'),
  (8, 'Rowan', 7.25,  'cancelled', '2026-05-11 10:00:00'),
  (9, 'Sasha', 1.00,  'placed',    '2026-05-11 11:00:00'),
  (9, 'Sasha', 2.00,  'placed',    '2026-05-11 12:00:00'),
  (9, 'Sasha', 3.00,  'shipped',   '2026-05-11 13:00:00'),
  (10, 'Taylor', 60.00, 'placed',  '2026-05-11 14:45:00')
) AS t(order_id, customer, amount, status, modified_at);
CREATE TABLE silver.orders AS SELECT order_id, customer, CAST(amount AS DECIMAL(10,2)) AS amount, status,
  CAST(modified_at AS TIMESTAMP) AS modified_at FROM (VALUES
  (1, 'Morgan', 33.00, 'delivered', '2026-04-01 10:00:00'),
  (7, 'Quinn', 5.00,  'placed',     '2026-05-10 08:00:00'),
  (8, 'Rowan', 7.25,  'placed',     '2026-05-10 09:00:00')
) AS t(order_id, customer, amount, status, modified_at);
CREATE TABLE ops.watermark AS SELECT 'silver.orders' AS table_name, TIMESTAMP '2026-05-10 09:00:00' AS high_water;
