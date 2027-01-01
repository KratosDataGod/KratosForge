CREATE TABLE sales AS
SELECT * FROM (VALUES
    (1, 'P1', 'S1', 2, 10.00::DECIMAL(12,2)),
    (2, 'P2', 'S2', 1, 25.00::DECIMAL(12,2)),
    (3, 'P1', 'S2', 3, 15.00::DECIMAL(12,2)),
    (4, 'P3', 'S1', 1, 8.00::DECIMAL(12,2)),
    (5, 'P2', 'S3', 2, 50.00::DECIMAL(12,2)),
    (6, 'P4', 'S3', 1, 12.00::DECIMAL(12,2))
) AS t(sale_id, product_id, store_id, qty, amount);

-- P4 went on sale before the product master caught up. Gift cards have no category.
CREATE TABLE products AS
SELECT * FROM (VALUES
    ('P1', 'Crisps', 'C1'),
    ('P2', 'Coffee beans', 'C2'),
    ('P3', 'Gift card', NULL)
) AS t(product_id, product_name, category_id);

CREATE TABLE categories AS
SELECT * FROM (VALUES ('C1', 'Snacks'), ('C2', 'Drinks')) AS t(category_id, category_name);

-- The nightly store load appends: S2 was renamed in March, and both rows are still here.
CREATE TABLE stores AS
SELECT * FROM (VALUES
    ('S1', 'Market Square', 'Leeds', TIMESTAMP '2026-01-05 02:00:00'),
    ('S2', 'Dock Road', 'Hull', TIMESTAMP '2026-01-05 02:00:00'),
    ('S2', 'Harbour Street', 'Hull', TIMESTAMP '2026-03-01 02:00:00'),
    ('S3', 'Station Parade', 'York', TIMESTAMP '2026-01-05 02:00:00')
) AS t(store_id, store_name, city, updated_at);
