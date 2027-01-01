CREATE OR REPLACE VIEW reporting.orders_2026 AS
SELECT o.order_id, o.order_ts, c.name, o.amount,
       (SELECT COUNT(*) FROM sales.orders AS x WHERE x.customer_id = o.customer_id AND x.order_ts >= TIMESTAMP '2026-01-01' AND x.order_ts < TIMESTAMP '2027-01-01') AS customer_orders_2026
FROM sales.orders AS o
JOIN sales.customers AS c ON c.customer_id = o.customer_id
WHERE o.order_ts >= TIMESTAMP '2026-01-01' AND o.order_ts < TIMESTAMP '2027-01-01';

SELECT order_id, order_ts, name, amount, customer_orders_2026 FROM reporting.orders_2026;
