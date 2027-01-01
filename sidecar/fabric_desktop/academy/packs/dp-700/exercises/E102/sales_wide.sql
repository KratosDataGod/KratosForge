-- Builds the wide sales table the store report reads: one row per sale, with its product, category and store.
CREATE OR REPLACE TABLE gold_sales_wide AS
SELECT s.sale_id, s.qty, s.amount,
       p.product_name, c.category_name, st.store_name, st.city
FROM sales s
JOIN products p ON p.product_id = s.product_id
JOIN categories c ON c.category_id = p.category_id
JOIN stores st ON st.store_id = s.store_id;

SELECT * FROM gold_sales_wide ORDER BY sale_id;
