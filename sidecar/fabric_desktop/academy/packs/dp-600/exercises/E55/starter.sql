-- Create agg_sales_month_store(month_start DATE, store_id, sales, orders, avg_order_value) from fact_sales.
-- orders counts orders, not lines; avg_order_value is sales / orders rounded to 2 decimals.


SELECT month_start, store_id, sales, orders, avg_order_value FROM agg_sales_month_store ORDER BY month_start, store_id;
