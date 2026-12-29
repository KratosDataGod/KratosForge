SELECT c.customer_id, c.name, count(*) AS orders, max(o.order_date) AS last_order
FROM customers AS c LEFT JOIN orders AS o ON o.customer_id = c.customer_id GROUP BY ALL ORDER BY c.customer_id;
