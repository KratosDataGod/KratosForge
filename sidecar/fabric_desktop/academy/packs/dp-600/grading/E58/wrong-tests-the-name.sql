CREATE TABLE orphan_sales AS
SELECT f.sale_id, f.product_id FROM fact_sales AS f LEFT JOIN dim_product AS p ON p.product_id = f.product_id
WHERE p.product_name IS NULL;
SELECT sale_id, product_id FROM orphan_sales ORDER BY sale_id;
