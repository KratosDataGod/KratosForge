CREATE VIEW v_sales_mart AS
SELECT *, f.quantity * f.unit_price AS sales_amount
FROM fact_sales AS f LEFT JOIN dim_product AS p USING (product_key) LEFT JOIN dim_store AS s USING (store_key);
SELECT COALESCE(category, 'Unknown') AS category, region, sum(sales_amount) AS sales
FROM v_sales_mart GROUP BY ALL ORDER BY category, region;
