CREATE SCHEMA sales;
CREATE SCHEMA reporting;
CREATE TABLE sales.customers AS SELECT * FROM (VALUES
  (1, 'Alder', 'Retail'), (2, 'Birch', 'Retail'), (3, 'Cedar', 'Wholesale')
) AS t(customer_id, name, segment);
CREATE TABLE sales.orders AS SELECT * FROM (VALUES
  (100, 1, TIMESTAMP '2025-12-31 22:10:00', 40.00::DECIMAL(10,2), 'shipped', 'gift wrap'),
  (101, 1, TIMESTAMP '2026-01-04 09:00:00', 25.00::DECIMAL(10,2), 'shipped', NULL),
  (102, 2, TIMESTAMP '2026-03-15 13:30:00', 60.00::DECIMAL(10,2), 'shipped', NULL),
  (103, 1, TIMESTAMP '2026-07-20 08:45:00', 15.00::DECIMAL(10,2), 'returned', 'damaged'),
  (104, 3, TIMESTAMP '2026-12-31 18:20:00', 90.00::DECIMAL(10,2), 'shipped', NULL),
  (105, 2, TIMESTAMP '2027-01-01 00:05:00', 30.00::DECIMAL(10,2), 'shipped', NULL)
) AS t(order_id, customer_id, order_ts, amount, status, notes);
