-- Create fact_inventory_snapshot(date_key, product_id, on_hand): one row per product per day, 1-5 May 2026,
-- with the stock at the end of each day. Days without movements carry the balance forward.


SELECT date_key, product_id, on_hand FROM fact_inventory_snapshot ORDER BY product_id, date_key;
