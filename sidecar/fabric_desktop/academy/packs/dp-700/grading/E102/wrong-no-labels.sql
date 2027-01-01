-- Every sale kept once, but missing product and category names are left empty.
CREATE OR REPLACE TABLE gold_sales_wide AS
WITH store_now AS (
    SELECT * FROM stores
    QUALIFY row_number() OVER (PARTITION BY store_id ORDER BY updated_at DESC) = 1
)
SELECT s.sale_id, s.qty, s.amount,
       p.product_name, c.category_name, st.store_name, st.city
FROM sales s
LEFT JOIN products p ON p.product_id = s.product_id
LEFT JOIN categories c ON c.category_id = p.category_id
LEFT JOIN store_now st ON st.store_id = s.store_id;

SELECT * FROM gold_sales_wide ORDER BY sale_id;
