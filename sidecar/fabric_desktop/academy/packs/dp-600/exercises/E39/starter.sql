-- Create the view v_sales_mart with these columns:
--   sale_id, date_key, product_name, category, store_name, region, quantity, sales_amount
-- Product 9 isn't in dim_product yet: keep its sale, with Unknown as its product and category.


SELECT category, region, sum(sales_amount) AS sales FROM v_sales_mart GROUP BY ALL ORDER BY category, region;
