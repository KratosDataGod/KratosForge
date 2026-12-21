    -- Rewrite this without subqueries in the SELECT list. It must return the same rows.
    SELECT c.customer_id, c.name,
       (SELECT count(*) FROM orders AS o WHERE o.customer_id = c.customer_id) AS orders,
       (SELECT max(o.order_date) FROM orders AS o WHERE o.customer_id = c.customer_id) AS last_order
FROM customers AS c ORDER BY c.customer_id;
