-- Order 5 kept, but with a NULL product key instead of the unknown member.
CREATE OR REPLACE TABLE fact_sales AS
SELECT o.order_id,
       COALESCE(c.customer_key, -1) AS customer_key,
       p.product_key,
       CAST(strftime(o.order_date, '%Y%m%d') AS INTEGER) AS date_key,
       o.amount
FROM stg_orders o
LEFT JOIN dim_customer c ON c.customer_code = upper(trim(o.customer_code))
LEFT JOIN dim_product p ON p.product_code = upper(trim(o.product_code));

SELECT * FROM fact_sales ORDER BY order_id;
