CREATE OR REPLACE VIEW reporting.orders_2026 AS
SELECT o.order_id, o.order_ts, c.name, o.amount,
       COUNT(*) OVER (PARTITION BY o.customer_id) AS customer_orders_2026
FROM sales.orders AS o
JOIN sales.customers AS c ON c.customer_id = o.customer_id
WHERE o.order_ts >= TIMESTAMP '2026-01-01' AND o.order_ts <= TIMESTAMP '2026-12-31';

SELECT order_id, order_ts, name, amount, customer_orders_2026 FROM reporting.orders_2026;
