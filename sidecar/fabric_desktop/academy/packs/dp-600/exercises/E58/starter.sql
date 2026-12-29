-- Create orphan_sales(sale_id, product_id): sales with a product_id that dim_product doesn't have.
-- A sale with no product_id isn't an orphan.


SELECT sale_id, product_id FROM orphan_sales ORDER BY sale_id;
