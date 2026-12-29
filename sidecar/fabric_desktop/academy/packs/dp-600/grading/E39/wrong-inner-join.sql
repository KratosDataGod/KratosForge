CREATE VIEW v_sales_mart AS
SELECT f.sale_id, f.date_key, p.product_name, p.category, s.store_name, s.region, f.quantity,
       f.quantity * f.unit_price AS sales_amount
FROM fact_sales AS f JOIN dim_product AS p ON p.product_key = f.product_key
JOIN dim_store AS s ON s.store_key = f.store_key;
SELECT category, region, sum(sales_amount) AS sales FROM v_sales_mart GROUP BY ALL ORDER BY category, region;
