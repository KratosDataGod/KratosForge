SELECT c.customer_id, c.name, COALESCE(o.orders, 0) AS orders, o.last_order
FROM customers AS c
LEFT JOIN (SELECT customer_id, count(*) AS orders, max(order_date) AS last_order FROM orders GROUP BY customer_id) AS o
       ON o.customer_id = c.customer_id
ORDER BY c.customer_id;
