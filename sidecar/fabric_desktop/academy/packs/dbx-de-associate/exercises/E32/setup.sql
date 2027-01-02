-- E32 practice data: silver as yesterday's retried job left it (the 9 March batch went in twice) and
-- today's batch in bronze. Deterministic; nothing random.
CREATE SCHEMA bronze;
CREATE SCHEMA silver;
CREATE TABLE silver.payments AS SELECT payment_id, customer_id, CAST(pay_date AS DATE) AS pay_date,
  CAST(amount AS DECIMAL(10,2)) AS amount FROM (VALUES
  ('p-01', 'c-1', '2026-03-08', 20.00), ('p-02', 'c-2', '2026-03-08', 35.00),
  ('p-03', 'c-1', '2026-03-09', 10.00), ('p-04', 'c-3', '2026-03-09', 50.00), ('p-05', 'c-3', '2026-03-09', 15.00),
  ('p-03', 'c-1', '2026-03-09', 10.00), ('p-04', 'c-3', '2026-03-09', 50.00), ('p-05', 'c-3', '2026-03-09', 15.00)
) AS t(payment_id, customer_id, pay_date, amount);
CREATE TABLE bronze.payments_batch AS SELECT payment_id, customer_id, CAST(pay_date AS DATE) AS pay_date,
  CAST(amount AS DECIMAL(10,2)) AS amount FROM (VALUES
  ('p-06', 'c-2', '2026-03-10', 12.50), ('p-07', 'c-4', '2026-03-10', 7.25), ('p-08', 'c-2', '2026-03-10', 30.00)
) AS t(payment_id, customer_id, pay_date, amount);
