CREATE TABLE orphan_sales AS
SELECT f.sale_id, f.product_id FROM fact_sales AS f
WHERE f.product_id IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM dim_product AS p WHERE p.product_id = f.product_id);

SELECT sale_id, product_id FROM orphan_sales ORDER BY sale_id;
