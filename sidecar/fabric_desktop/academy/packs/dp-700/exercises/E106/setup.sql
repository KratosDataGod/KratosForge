CREATE SCHEMA sales;
CREATE TABLE sales.orders AS SELECT * FROM (VALUES
  ('A-100', 'North'), ('A-101', 'South'), ('A-102', 'North'), ('A-103', 'West')
) AS t(order_ref, region);
CREATE TABLE sales.returns_raw AS SELECT * FROM (VALUES
  (1, 'A-100', '2026-05-02', 2, 30.00::DECIMAL(10,2)),
  (2, 'A-101', 'n/a', 1, 12.50::DECIMAL(10,2)),
  (3, 'A-102', '2026-05-04', 0, 8.00::DECIMAL(10,2)),
  (4, 'A-103', '2026-04-31', 3, 45.00::DECIMAL(10,2))
) AS t(return_id, order_ref, returned_on, qty, refund);
