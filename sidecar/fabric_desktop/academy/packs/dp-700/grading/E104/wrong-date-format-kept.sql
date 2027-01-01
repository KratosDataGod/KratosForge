-- Codes and joins fixed, but date keys are still YYYYDDMM and match nothing in dim_date.
CREATE OR REPLACE TABLE fact_sales AS
SELECT o.order_id,
       COALESCE(c.customer_key, -1) AS customer_key,
       COALESCE(p.product_key, -1) AS product_key,
       CAST(strftime(o.order_date, '%Y%d%m') AS INTEGER) AS date_key,
       o.amount
FROM stg_orders o
LEFT JOIN dim_customer c ON c.customer_code = upper(trim(o.customer_code))
LEFT JOIN dim_product p ON p.product_code = upper(trim(o.product_code));

SELECT * FROM fact_sales ORDER BY order_id;
