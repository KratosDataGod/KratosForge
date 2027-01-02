-- Joins and date keys fixed, but ' c-002' and 'p-a' fall to the unknown member.
CREATE OR REPLACE TABLE fact_sales AS
SELECT o.order_id,
       COALESCE(c.customer_key, -1) AS customer_key,
       COALESCE(p.product_key, -1) AS product_key,
       CAST(strftime(o.order_date, '%Y%m%d') AS INTEGER) AS date_key,
       o.amount
FROM stg_orders o
LEFT JOIN dim_customer c ON c.customer_code = o.customer_code
LEFT JOIN dim_product p ON p.product_code = o.product_code;

SELECT * FROM fact_sales ORDER BY order_id;
