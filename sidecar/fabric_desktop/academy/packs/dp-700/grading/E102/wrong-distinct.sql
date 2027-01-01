-- SELECT DISTINCT can't remove the repeats: the two S2 rows have different names.
CREATE OR REPLACE TABLE gold_sales_wide AS
SELECT DISTINCT s.sale_id, s.qty, s.amount,
       COALESCE(p.product_name, 'Unknown product') AS product_name,
       COALESCE(c.category_name, 'Uncategorized') AS category_name, st.store_name, st.city
FROM sales s
LEFT JOIN products p ON p.product_id = s.product_id
LEFT JOIN categories c ON c.category_id = p.category_id
LEFT JOIN stores st ON st.store_id = s.store_id;

SELECT * FROM gold_sales_wide ORDER BY sale_id;
