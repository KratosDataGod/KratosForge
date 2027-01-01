SELECT c.customer_id, c.name, c.email
FROM sales.customers AS c
LEFT JOIN sales.orders AS o ON o.customer_id = c.customer_id
WHERE o.order_id IS NULL AND o.order_date >= DATE '2026-05-01';
