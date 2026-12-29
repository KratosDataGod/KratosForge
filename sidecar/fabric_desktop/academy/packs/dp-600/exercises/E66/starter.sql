-- Every customer with their number of 2026 orders (0 if none), ordered by customer_id.
-- Columns: customer_id, name, orders_2026. This version loses customers 2 and 4: fix it.
SELECT c.customer_id, c.name, count(o.order_id) AS orders_2026
FROM customers AS c
LEFT JOIN orders AS o ON o.customer_id = c.customer_id
WHERE o.order_date >= DATE '2026-01-01' AND o.order_date < DATE '2027-01-01'
GROUP BY ALL ORDER BY c.customer_id;
