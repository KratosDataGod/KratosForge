INSERT INTO tgt_orders
SELECT * FROM src_orders
WHERE modified_at > (SELECT last_modified FROM etl_watermark WHERE table_name = 'orders');
UPDATE etl_watermark SET last_modified = (SELECT max(modified_at) FROM src_orders) WHERE table_name = 'orders';
SELECT order_id, amount, (SELECT last_modified FROM etl_watermark WHERE table_name = 'orders') AS watermark
FROM tgt_orders ORDER BY order_id;
