-- SUM(DISTINCT shipping) drops orders that happen to share a shipping amount.
CREATE OR REPLACE TABLE gold_daily_sales AS
SELECT o.order_date AS sales_date,
       CASE WHEN GROUPING(o.region) = 1 THEN 'All regions'
            ELSE COALESCE(o.region, 'Unknown') END AS region_label,
       COUNT(DISTINCT o.order_id) AS orders,
       SUM(l.qty * l.price) AS items_revenue,
       SUM(DISTINCT o.shipping) AS shipping
FROM orders o
JOIN order_lines l ON l.order_id = o.order_id
GROUP BY GROUPING SETS ((o.order_date, o.region), (o.order_date));

SELECT * FROM gold_daily_sales ORDER BY sales_date, region_label;
