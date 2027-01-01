    -- E107: make reporting.orders_2026 fast without changing what it returns. Keep the SELECT at the end:
    -- the report reads order_id, order_ts, name, amount and customer_orders_2026.

CREATE OR REPLACE VIEW reporting.orders_2026 AS
SELECT o.*, c.name,
       (SELECT COUNT(*) FROM sales.orders AS x
        WHERE x.customer_id = o.customer_id AND YEAR(x.order_ts) = 2026) AS customer_orders_2026
FROM sales.orders AS o
JOIN sales.customers AS c ON c.customer_id = o.customer_id
WHERE YEAR(o.order_ts) = 2026;

SELECT order_id, order_ts, name, amount, customer_orders_2026 FROM reporting.orders_2026;
