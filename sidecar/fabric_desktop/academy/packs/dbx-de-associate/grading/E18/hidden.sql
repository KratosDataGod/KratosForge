-- E18 grading data the learner never sees: two missing days, a day that loaded only half its rows before
-- the job failed, an old day the extract no longer keeps, and nothing new today.
CREATE SCHEMA source;
CREATE SCHEMA bronze;
CREATE TABLE source.orders_extract AS SELECT order_id, CAST(amount AS DECIMAL(10,2)) AS amount,
  CAST(batch_date AS DATE) AS batch_date FROM (VALUES
  (11, 1.00, '2026-06-10'), (12, 2.00, '2026-06-10'),
  (13, 3.00, '2026-06-11'),
  (14, 4.00, '2026-06-12'), (15, 5.00, '2026-06-12'), (16, 6.00, '2026-06-12'), (17, 7.00, '2026-06-12'),
  (18, 8.00, '2026-06-13'),
  (19, 9.00, '2026-06-14')
) AS t(order_id, amount, batch_date);
CREATE TABLE bronze.orders AS SELECT order_id, CAST(amount AS DECIMAL(10,2)) AS amount,
  CAST(batch_date AS DATE) AS batch_date FROM (VALUES
  (1, 0.50, '2026-06-01'),
  (11, 1.00, '2026-06-10'), (12, 2.00, '2026-06-10'),
  (14, 4.00, '2026-06-12'), (15, 5.00, '2026-06-12'),
  (19, 9.00, '2026-06-14')
) AS t(order_id, amount, batch_date);
