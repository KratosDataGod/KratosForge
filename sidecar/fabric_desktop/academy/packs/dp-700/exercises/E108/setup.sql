CREATE SCHEMA sales;
CREATE TABLE sales.customers AS SELECT * FROM (VALUES
  (1, 'Alder', 'alder@example.com'), (2, 'Birch', 'birch@example.com'),
  (3, 'Cedar', 'cedar@example.com'), (4, 'Dogwood', 'dogwood@example.com')
) AS t(customer_id, name, email);
CREATE TABLE sales.orders AS SELECT * FROM (VALUES
  (10, 1, DATE '2026-05-20'), (11, 2, DATE '2026-03-02'), (12, NULL, DATE '2026-05-25'),
  (13, 3, DATE '2026-05-28'), (14, 2, DATE '2026-01-15')
) AS t(order_id, customer_id, order_date);
