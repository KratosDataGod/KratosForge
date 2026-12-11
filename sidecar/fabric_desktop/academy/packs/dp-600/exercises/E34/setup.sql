-- The target: orders 1 and 2 are no longer in the extract.
CREATE TABLE tgt_orders (order_id INTEGER, amount DECIMAL(10,2), modified_at TIMESTAMP);
INSERT INTO tgt_orders VALUES
    (1, 10.00, TIMESTAMP '2026-02-20 08:00:00'), (2, 20.00, TIMESTAMP '2026-02-21 08:00:00'),
    (3, 30.00, TIMESTAMP '2026-02-25 08:00:00'), (4, 40.00, TIMESTAMP '2026-02-27 08:00:00'),
    (5, 50.00, TIMESTAMP '2026-03-01 10:00:00');

-- Tonight's extract: recent changes, plus rows already loaded.
CREATE TABLE src_orders (order_id INTEGER, amount DECIMAL(10,2), modified_at TIMESTAMP);
INSERT INTO src_orders VALUES
    (3, 35.00, TIMESTAMP '2026-03-02 09:00:00'), (4, 40.00, TIMESTAMP '2026-02-27 08:00:00'),
    (5, 50.00, TIMESTAMP '2026-03-01 10:00:00'), (6, 60.00, TIMESTAMP '2026-03-02 11:00:00'),
    (7, 70.00, TIMESTAMP '2026-03-03 08:00:00');

CREATE TABLE etl_watermark (table_name VARCHAR, last_modified TIMESTAMP);
INSERT INTO etl_watermark VALUES ('orders', TIMESTAMP '2026-03-01 10:00:00');
