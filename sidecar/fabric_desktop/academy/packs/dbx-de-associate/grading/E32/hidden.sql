-- E32 grading data the learner never sees: a batch that went in three times, a payment the provider
-- sent twice in today's batch, and an older day with no duplicates.
CREATE SCHEMA bronze;
CREATE SCHEMA silver;
CREATE TABLE silver.payments AS SELECT payment_id, customer_id, CAST(pay_date AS DATE) AS pay_date,
  CAST(amount AS DECIMAL(10,2)) AS amount FROM (VALUES
  ('x-1', 'k-1', '2026-07-01', 1.10),
  ('x-2', 'k-2', '2026-07-02', 2.20), ('x-3', 'k-2', '2026-07-02', 3.30),
  ('x-2', 'k-2', '2026-07-02', 2.20), ('x-3', 'k-2', '2026-07-02', 3.30),
  ('x-2', 'k-2', '2026-07-02', 2.20), ('x-3', 'k-2', '2026-07-02', 3.30)
) AS t(payment_id, customer_id, pay_date, amount);
CREATE TABLE bronze.payments_batch AS SELECT payment_id, customer_id, CAST(pay_date AS DATE) AS pay_date,
  CAST(amount AS DECIMAL(10,2)) AS amount FROM (VALUES
  ('x-4', 'k-3', '2026-07-03', 4.40), ('x-5', 'k-1', '2026-07-03', 5.55), ('x-5', 'k-1', '2026-07-03', 5.55),
  ('x-6', 'k-3', '2026-07-03', 6.60)
) AS t(payment_id, customer_id, pay_date, amount);
