CREATE VIEW v_sales_mart AS
SELECT f.sale_id, f.date_key,
       COALESCE(p.product_name, 'Unknown') AS product_name,
       COALESCE(p.category, 'Unknown') AS category,
       s.store_name, s.region, f.quantity,
       f.quantity * f.unit_price AS sales_amount
FROM fact_sales AS f
LEFT JOIN dim_product AS p ON p.product_key = f.product_key
LEFT JOIN dim_store AS s ON s.store_key = f.store_key;

SELECT category, region, sum(sales_amount) AS sales FROM v_sales_mart GROUP BY ALL ORDER BY category, region;
