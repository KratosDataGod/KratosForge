-- Totals each order's lines first, so the join keeps one row per order.
CREATE OR REPLACE TABLE gold_daily_sales AS
WITH per_order AS (
    SELECT order_id, SUM(qty * price) AS items_revenue
    FROM order_lines
    GROUP BY order_id
)
SELECT o.order_date AS sales_date,
       CASE WHEN GROUPING(o.region) = 1 THEN 'All regions'
            ELSE COALESCE(o.region, 'Unknown') END AS region_label,
       COUNT(*) AS orders,
       SUM(l.items_revenue) AS items_revenue,
       SUM(o.shipping) AS shipping
FROM orders o
JOIN per_order l ON l.order_id = o.order_id
GROUP BY GROUPING SETS ((o.order_date, o.region), (o.order_date));

SELECT * FROM gold_daily_sales ORDER BY sales_date, region_label;
