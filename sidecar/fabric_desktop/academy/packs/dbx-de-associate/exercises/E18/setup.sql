-- E18 practice data: the source's daily extract (it keeps the last five days) and bronze as the daily
-- job left it. On 2026-03-03 the job failed, and the next run moved on without that day. Deterministic.
CREATE SCHEMA source;
CREATE SCHEMA bronze;
CREATE TABLE source.orders_extract AS SELECT order_id, CAST(amount AS DECIMAL(10,2)) AS amount,
  CAST(batch_date AS DATE) AS batch_date FROM (VALUES
  (201, 10.00, '2026-03-02'), (202, 22.50, '2026-03-02'),
  (203, 5.00,  '2026-03-03'), (204, 75.00, '2026-03-03'), (205, 8.25, '2026-03-03'),
  (206, 13.00, '2026-03-04'),
  (207, 40.00, '2026-03-05'), (208, 19.99, '2026-03-05'),
  (209, 60.00, '2026-03-06'), (210, 2.50,  '2026-03-06')
) AS t(order_id, amount, batch_date);
CREATE TABLE bronze.orders AS SELECT order_id, CAST(amount AS DECIMAL(10,2)) AS amount,
  CAST(batch_date AS DATE) AS batch_date FROM (VALUES
  (198, 31.00, '2026-03-01'), (199, 4.75, '2026-03-01'), (200, 12.00, '2026-03-01'),
  (201, 10.00, '2026-03-02'), (202, 22.50, '2026-03-02'),
  (206, 13.00, '2026-03-04'),
  (207, 40.00, '2026-03-05'), (208, 19.99, '2026-03-05')
) AS t(order_id, amount, batch_date);
