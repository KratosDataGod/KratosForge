CREATE TABLE products_enriched AS
SELECT p.product_id, p.product_name, COALESCE(m.category, 'Unmapped') AS category
FROM products AS p
LEFT JOIN category_map AS m ON m.source_key = lower(trim(p.source_category));

SELECT product_id, category FROM products_enriched ORDER BY product_id;
