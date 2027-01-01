-- Loads fact_sales from the CRM staging table: one row per order, with the dimension keys the model joins on.
-- A code the dimension doesn't have gets the unknown member, -1.
CREATE OR REPLACE TABLE fact_sales AS
SELECT o.order_id,
       COALESCE(c.customer_key, -1) AS customer_key,
       p.product_key,
       CAST(strftime(o.order_date, '%Y%d%m') AS INTEGER) AS date_key,
       o.amount
FROM stg_orders o
LEFT JOIN dim_customer c ON c.customer_code = o.customer_code
JOIN dim_product p ON p.product_code = o.product_code;

SELECT * FROM fact_sales ORDER BY order_id;
