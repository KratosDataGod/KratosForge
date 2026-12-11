CREATE TABLE agg_sales_month_store AS
SELECT CAST(date_trunc('month', sale_date) AS DATE) AS month_start, store_id,
       sum(amount) AS sales,
       count(DISTINCT order_id) AS orders,
       round(sum(amount) / count(DISTINCT order_id), 2) AS avg_order_value
FROM fact_sales GROUP BY ALL;

SELECT month_start, store_id, sales, orders, avg_order_value FROM agg_sales_month_store ORDER BY month_start, store_id;
