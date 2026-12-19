    CREATE TABLE dim_product AS
    SELECT sku, product_name, category FROM sales_products
    UNION ALL
    SELECT 'SKU-' || i.item_code, i.description, c.category
    FROM inventory_items AS i JOIN category_codes AS c ON c.category_code = i.category_code
    WHERE 'SKU-' || i.item_code NOT IN (SELECT sku FROM sales_products);

    WITH s AS (SELECT d.category, sum(f.units) AS units_sold FROM fact_sales AS f
           JOIN dim_product AS d ON d.sku = f.sku GROUP BY d.category),
     i AS (SELECT d.category, sum(v.on_hand) AS on_hand FROM fact_inventory AS v
           JOIN dim_product AS d ON d.sku = 'SKU-' || v.item_code GROUP BY d.category)
SELECT COALESCE(s.category, i.category) AS category, COALESCE(s.units_sold, 0) AS units_sold, COALESCE(i.on_hand, 0) AS on_hand
FROM s FULL JOIN i ON i.category = s.category
ORDER BY category;
