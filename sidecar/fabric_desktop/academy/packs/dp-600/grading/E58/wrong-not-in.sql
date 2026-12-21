CREATE TABLE orphan_sales AS
SELECT sale_id, product_id FROM fact_sales WHERE product_id NOT IN (SELECT product_id FROM dim_product);
SELECT sale_id, product_id FROM orphan_sales ORDER BY sale_id;
