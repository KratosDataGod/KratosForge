-- Builds the daily sales summary the finance dashboard reads.
-- The dashboard expects the day's subtotal row to read 'All regions' and a sale with no region to read exactly 'Unknown'.
CREATE OR REPLACE TABLE gold_daily_sales AS
SELECT o.order_date AS sales_date,
       COALESCE(o.region, 'All regions') AS region_label,
       COUNT(*) AS orders,
       SUM(l.qty * l.price) AS items_revenue,
       SUM(o.shipping) AS shipping
FROM orders o
JOIN order_lines l ON l.order_id = o.order_id
GROUP BY GROUPING SETS ((o.order_date, o.region), (o.order_date));

SELECT * FROM gold_daily_sales ORDER BY sales_date, region_label;
