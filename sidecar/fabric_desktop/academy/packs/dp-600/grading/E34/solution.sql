UPDATE tgt_orders AS t SET amount = s.amount, modified_at = s.modified_at
FROM src_orders AS s
WHERE s.order_id = t.order_id
  AND s.modified_at > (SELECT last_modified FROM etl_watermark WHERE table_name = 'orders');

INSERT INTO tgt_orders
SELECT s.order_id, s.amount, s.modified_at FROM src_orders AS s
WHERE s.modified_at > (SELECT last_modified FROM etl_watermark WHERE table_name = 'orders')
  AND NOT EXISTS (SELECT 1 FROM tgt_orders AS t WHERE t.order_id = s.order_id);

UPDATE etl_watermark
SET last_modified = (SELECT max(modified_at) FROM src_orders
                     WHERE modified_at > (SELECT last_modified FROM etl_watermark WHERE table_name = 'orders'))
WHERE table_name = 'orders';

SELECT order_id, amount, (SELECT last_modified FROM etl_watermark WHERE table_name = 'orders') AS watermark
FROM tgt_orders ORDER BY order_id;
