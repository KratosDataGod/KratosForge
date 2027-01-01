-- Store rows fixed, joins not: sales 4 and 6 are still lost.
CREATE OR REPLACE TABLE gold_sales_wide AS
WITH store_now AS (
    SELECT * FROM stores
    QUALIFY row_number() OVER (PARTITION BY store_id ORDER BY updated_at DESC) = 1
)
SELECT s.sale_id, s.qty, s.amount,
       COALESCE(p.product_name, 'Unknown product') AS product_name,
       COALESCE(c.category_name, 'Uncategorized') AS category_name, st.store_name, st.city
FROM sales s
JOIN products p ON p.product_id = s.product_id
JOIN categories c ON c.category_id = p.category_id
JOIN store_now st ON st.store_id = s.store_id;

SELECT * FROM gold_sales_wide ORDER BY sale_id;
