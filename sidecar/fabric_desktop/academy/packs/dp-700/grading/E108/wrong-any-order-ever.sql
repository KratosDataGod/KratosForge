SELECT c.customer_id, c.name, c.email
FROM sales.customers AS c
WHERE NOT EXISTS (
    SELECT 1 FROM sales.orders AS o
    WHERE o.customer_id = c.customer_id AND o.order_date >= DATE '1900-01-01'
);
