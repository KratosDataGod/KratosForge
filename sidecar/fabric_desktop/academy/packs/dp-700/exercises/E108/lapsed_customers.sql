    -- E108: the win-back list (customers with no order since 1 May 2026) comes back empty. Fix it.

SELECT c.customer_id, c.name, c.email
FROM sales.customers AS c
WHERE c.customer_id NOT IN (
    SELECT o.customer_id FROM sales.orders AS o
    WHERE o.order_date >= DATE '2026-05-01'
);
