-- Create dim_product_flat(product_key, product_name, subcategory, category, department), one row per product.
-- A level that's missing is 'Unknown'.


SELECT product_key, product_name, subcategory, category, department FROM dim_product_flat ORDER BY product_key;
