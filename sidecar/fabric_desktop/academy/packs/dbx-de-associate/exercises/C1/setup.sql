-- C1 practice data: a shop's order files. Deterministic; nothing random.
-- bronze.orders already holds day 1 (landed before the tills started sending channel), and silver.orders
-- holds day 1 cleaned. landing.order_drops is what the tills send: each row goes into the file named
-- file_name, which arrives in arrival 1 (before the first run) or arrival 2 (between the runs). Every
-- value in the files is text; a NULL value is left out of its file, and channel is NULL in files sent
-- before the tills started sending it.
CREATE SCHEMA bronze;
CREATE SCHEMA silver;
CREATE SCHEMA landing;
CREATE TABLE bronze.products AS SELECT * FROM (VALUES
  ('P1', 'Espresso beans 1kg', 'Coffee'),
  ('P2', 'Oat milk 1l',        'Dairy-free'),
  ('P3', 'Ceramic mug',        'Homeware')
) AS t(product_id, product_name, category);
CREATE TABLE bronze.orders AS SELECT * FROM (VALUES
  ('1001', '501', 'p1', '2', '12.50', '2026-03-01 09:15:00', 'placed',   '2026-03-01 09:15:00'),
  ('1002', '502', 'P2', '1', '3.20',  '2026-03-01 10:02:00', 'Shipped ', '2026-03-01 10:02:00'),
  ('1003', '503', 'P3', '4', '8.00',  '01/03/2026 11:30',    'placed',   '2026-03-01 11:30:00'),
  ('1004', NULL,  'P1', '1', '12.50', '2026-03-01 12:00:00', 'placed',   '2026-03-01 12:00:00')
) AS t(order_id, customer_id, product_id, qty, unit_price, order_ts, status, updated_at);
CREATE TABLE silver.orders AS SELECT order_id::INTEGER AS order_id, customer_id::INTEGER AS customer_id, product_id,
  qty::INTEGER AS qty, unit_price::DECIMAL(10,2) AS unit_price, (order_ts || '+00')::TIMESTAMPTZ AS order_ts, status, channel,
  (updated_at || '+00')::TIMESTAMPTZ AS updated_at FROM (VALUES
  (1001, 501, 'P1', 2, '12.50', '2026-03-01 09:15:00', 'placed',  'unknown', '2026-03-01 09:15:00'),
  (1002, 502, 'P2', 1, '3.20',  '2026-03-01 10:02:00', 'shipped', 'unknown', '2026-03-01 10:02:00'),
  (1003, 503, 'P3', 4, '8.00',  '2026-03-01 11:30:00', 'placed',  'unknown', '2026-03-01 11:30:00')
) AS t(order_id, customer_id, product_id, qty, unit_price, order_ts, status, channel, updated_at);
CREATE TABLE landing.order_drops AS SELECT * FROM (VALUES
  (1, 'orders-2026-03-02.json', '1005', '504', 'P2', '2',    '3.20',  '2026-03-02 08:45:00', 'placed',    '2026-03-02 08:45:00', NULL),
  (1, 'orders-2026-03-02.json', '1005', '504', 'P2', '2',    '3.20',  '2026-03-02 08:45:00', 'placed',    '2026-03-02 08:45:00', NULL),
  (1, 'orders-2026-03-02.json', '1006', '505', 'p4', '1',    '25.00', '02/03/2026 09:10',    'PLACED',    '2026-03-02 09:10:00', NULL),
  (1, 'orders-2026-03-02.json', '1007', '501', 'P1', '0',    '12.50', '2026-03-02 10:00:00', 'placed',    '2026-03-02 10:00:00', NULL),
  (1, 'orders-2026-03-02.json', '1015', '506', 'P3', NULL,   '8.00',  '2026-03-02 11:00:00', 'placed',    '2026-03-02 11:00:00', NULL),
  (1, 'orders-2026-03-03.json', '1008', '502', 'P3', '1',    '8.00',  '2026-03-03 09:00:00', 'placed',    '2026-03-03 09:00:00', 'web'),
  (1, 'orders-2026-03-03.json', '1009', '506', 'P1', 'two',  '12.50', '2026-03-03 09:30:00', 'placed',    '2026-03-03 09:30:00', 'store'),
  (1, 'orders-2026-03-03.json', '1002', '502', 'P2', '2',    '3.20',  '2026-03-01 10:02:00', 'shipped',   '2026-03-03 10:00:00', ' Web'),
  (1, 'orders-2026-03-03.json', '1010', '503', 'P2', '3',    '-3.20', '2026-03-03 11:00:00', 'placed',    '2026-03-03 11:00:00', 'store'),
  (1, 'orders-2026-03-03.json', '1014', '508', 'P1', '1',    '12.50', '03/03/2026 12:15',    'placed',    '2026-03-03 12:15:00', 'STORE'),
  (2, 'orders-2026-03-04.json', '1003', '503', 'P3', '4',    '8.00',  '01/03/2026 11:30',    'cancelled', '2026-03-04 08:00:00', 'store'),
  (2, 'orders-2026-03-04.json', '1011', '507', 'P3', '2',    '8.00',  '04/03/2026 09:20',    'placed',    '2026-03-04 09:20:00', 'web'),
  (2, 'orders-2026-03-04.json', '1013', '507', 'P2', '5',    '3.20',  '2026-03-04 10:05:00', 'placed',    '2026-03-04 10:05:00', 'web'),
  (2, 'orders-2026-03-04.json', '1001', '501', 'P1', '2',    'n/a',   '2026-03-01 09:15:00', 'placed',    '2026-03-04 10:30:00', 'store'),
  (2, 'orders-2026-03-04.json', '1012', '508', 'P1', '1',    '12.50', '2026-13-04 10:00:00', 'placed',    '2026-03-04 11:00:00', 'web'),
  (2, 'orders-2026-03-04.json', '1008', '502', 'P3', '3',    '8.00',  '2026-03-03 09:00:00', 'placed',    '2026-03-03 08:30:00', 'web')
) AS t(arrival, file_name, order_id, customer_id, product_id, qty, unit_price, order_ts, status, updated_at, channel);
