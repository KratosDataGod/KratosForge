-- C1 grading data the learner never sees: other orders, a product missing from bronze.products, the tills
-- starting to send channel only in the second arrival, a quarantined order that a correction makes valid,
-- a correction in the same file as its order, a blank customer_id, a free item, an older version that
-- arrives late and a record sent again in a later file.
CREATE SCHEMA bronze;
CREATE SCHEMA silver;
CREATE SCHEMA landing;
CREATE TABLE bronze.products AS SELECT * FROM (VALUES
  ('P1', 'Espresso beans 1kg', 'Coffee'),
  ('P2', 'Oat milk 1l',        'Dairy-free'),
  ('P3', 'Ceramic mug',        'Homeware'),
  ('P5', 'Tea sampler',        'Tea')
) AS t(product_id, product_name, category);
CREATE TABLE bronze.orders AS SELECT * FROM (VALUES
  ('2001', '601', 'P1', '1', '12.50', '2026-04-10 09:00:00', 'placed', '2026-04-10 09:00:00'),
  ('2002', '602', 'P5', '2', '4.75',  '10/04/2026 10:00',    'placed', '2026-04-10 10:00:00'),
  ('2003', '603', 'P2', '1', '3.20',  '2026-04-10 11:00:00', 'placed', '2026-04-10 11:00:00'),
  ('2004', '',    'P3', '1', '8.00',  '2026-04-10 12:00:00', 'placed', '2026-04-10 12:00:00')
) AS t(order_id, customer_id, product_id, qty, unit_price, order_ts, status, updated_at);
CREATE TABLE silver.orders AS SELECT order_id::INTEGER AS order_id, customer_id::INTEGER AS customer_id, product_id,
  qty::INTEGER AS qty, unit_price::DECIMAL(10,2) AS unit_price, (order_ts || '+00')::TIMESTAMPTZ AS order_ts, status, channel,
  (updated_at || '+00')::TIMESTAMPTZ AS updated_at FROM (VALUES
  (2001, 601, 'P1', 1, '12.50', '2026-04-10 09:00:00', 'placed', 'unknown', '2026-04-10 09:00:00'),
  (2002, 602, 'P5', 2, '4.75',  '2026-04-10 10:00:00', 'placed', 'unknown', '2026-04-10 10:00:00'),
  (2003, 603, 'P2', 1, '3.20',  '2026-04-10 11:00:00', 'placed', 'unknown', '2026-04-10 11:00:00')
) AS t(order_id, customer_id, product_id, qty, unit_price, order_ts, status, channel, updated_at);
CREATE TABLE landing.order_drops AS SELECT * FROM (VALUES
  (1, 'orders-2026-04-11.json', '2005', '604', 'P5', '2',   '4.75',  '2026-04-11 08:00:00', 'placed',    '2026-04-11 08:00:00', NULL),
  (1, 'orders-2026-04-11.json', '2005', '604', 'P5', '3',   '4.75',  '2026-04-11 08:00:00', 'placed',    '2026-04-11 09:30:00', NULL),
  (1, 'orders-2026-04-11.json', '2006', '605', 'P9', '1',   '30.00', '11/04/2026 09:00',    'Placed',    '2026-04-11 09:00:00', NULL),
  (1, 'orders-2026-04-11.json', '2007', '606', 'P1', ' 2 ', '12.50', '2026-04-11 10:00:00', 'placed',    '2026-04-11 10:00:00', NULL),
  (1, 'orders-2026-04-11.json', '2008', '607', 'P2', '-1',  '3.20',  '2026-04-11 11:00:00', 'placed',    '2026-04-11 11:00:00', NULL),
  (1, 'orders-2026-04-11.json', '2009', '608', 'P3', '1',   '0.00',  '2026-04-11 12:00:00', 'placed',    '2026-04-11 12:00:00', NULL),
  (1, 'orders-2026-04-11.json', '2010', '606', 'P2', '1',   '3.20',  '2026-04-11 13:00:00', ' SHIPPED',  '2026-04-11 13:00:00', NULL),
  (2, 'orders-2026-04-12.json', '2004', '609', 'P3', '1',   '8.00',  '2026-04-10 12:00:00', 'placed',    '2026-04-12 08:00:00', 'web'),
  (2, 'orders-2026-04-12.json', '2002', '602', 'P5', '2',   '4.75',  '10/04/2026 10:00',    'Cancelled', '2026-04-12 09:00:00', 'store'),
  (2, 'orders-2026-04-12.json', '2011', '610', 'P1', '1',   '12.50', '12-04-2026 10:00',    'placed',    '2026-04-12 10:00:00', 'web'),
  (2, 'orders-2026-04-12.json', '2012', NULL,  'P2', '2',   '3.20',  '2026-04-12 11:00:00', 'placed',    '2026-04-12 11:00:00', 'store'),
  (2, 'orders-2026-04-12.json', '2007', '606', 'P1', '9',   '12.50', '2026-04-11 10:00:00', 'placed',    '2026-04-11 09:59:00', 'web'),
  (2, 'orders-2026-04-12.json', '2013', '612', 'P5', '4',   'abc',   '2026-04-12 12:00:00', 'placed',    '2026-04-12 12:00:00', 'web'),
  (2, 'orders-2026-04-12.json', '2014', '613', 'P1', '2',   '12.50', '2026-04-12 12:30:00', 'placed',    '2026-04-12 12:30:00', NULL),
  (2, 'orders-2026-04-12.json', '2015', '614', 'P2', '3',   '3.20',  '12/04/2026 13:00',    'placed',    '2026-04-12 13:00:00', 'Store'),
  (2, 'orders-2026-04-12.json', '2010', '606', 'P2', '1',   '3.20',  '2026-04-11 13:00:00', ' SHIPPED',  '2026-04-11 13:00:00', NULL),
  (2, 'orders-2026-04-12.json', '2003', '603', 'P2', '1',   '3.10',  '2026-04-10 11:00:00', 'placed',    '2026-04-12 14:00:00', 'web')
) AS t(arrival, file_name, order_id, customer_id, product_id, qty, unit_price, order_ts, status, updated_at, channel);
