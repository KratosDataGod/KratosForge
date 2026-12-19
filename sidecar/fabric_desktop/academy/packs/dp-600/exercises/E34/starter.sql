-- Load the rows of src_orders changed after the 'orders' watermark into tgt_orders:
-- update the ones that exist, insert the new ones, then move the watermark forward.
-- Keep orders 1 and 2: the extract doesn't carry them any more.


SELECT order_id, amount, (SELECT last_modified FROM etl_watermark WHERE table_name = 'orders') AS watermark
FROM tgt_orders ORDER BY order_id;
