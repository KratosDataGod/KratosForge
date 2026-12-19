    -- Create dim_product(sku, product_name, category), one row per product from both systems.
    -- Inventory's item_code 001 is sku SKU-001; translate its category codes with category_codes.
    -- When both systems have a product, use the sales system's name and category.


    WITH s AS (SELECT d.category, sum(f.units) AS units_sold FROM fact_sales AS f
           JOIN dim_product AS d ON d.sku = f.sku GROUP BY d.category),
     i AS (SELECT d.category, sum(v.on_hand) AS on_hand FROM fact_inventory AS v
           JOIN dim_product AS d ON d.sku = 'SKU-' || v.item_code GROUP BY d.category)
SELECT COALESCE(s.category, i.category) AS category, COALESCE(s.units_sold, 0) AS units_sold, COALESCE(i.on_hand, 0) AS on_hand
FROM s FULL JOIN i ON i.category = s.category
ORDER BY category;
