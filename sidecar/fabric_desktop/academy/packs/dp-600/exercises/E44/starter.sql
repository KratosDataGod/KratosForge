-- Create products_enriched (product_id, product_name, category) with the category from category_map.
-- Match whatever the case and spaces. A product the map doesn't know gets 'Unmapped'.


SELECT product_id, category FROM products_enriched ORDER BY product_id;
