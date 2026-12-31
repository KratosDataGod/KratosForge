CREATE TABLE orders AS
SELECT * FROM (VALUES
    (1, DATE '2026-05-01', 'North', 5.00::DECIMAL(12,2)),
    (2, DATE '2026-05-01', 'South', 5.00::DECIMAL(12,2)),
    (3, DATE '2026-05-01', NULL, 3.00::DECIMAL(12,2)),
    (4, DATE '2026-05-02', 'North', 5.00::DECIMAL(12,2)),
    (5, DATE '2026-05-02', 'North', 0.00::DECIMAL(12,2))
) AS t(order_id, order_date, region, shipping);

-- Order 3 came from a channel that doesn't record a region.
CREATE TABLE order_lines AS
SELECT * FROM (VALUES
    (1, 1, 2, 10.00::DECIMAL(12,2)),
    (1, 2, 1, 5.00::DECIMAL(12,2)),
    (2, 1, 1, 20.00::DECIMAL(12,2)),
    (3, 1, 3, 2.50::DECIMAL(12,2)),
    (3, 2, 1, 1.00::DECIMAL(12,2)),
    (4, 1, 1, 12.00::DECIMAL(12,2)),
    (4, 2, 2, 3.00::DECIMAL(12,2)),
    (4, 3, 1, 4.00::DECIMAL(12,2)),
    (5, 1, 1, 7.00::DECIMAL(12,2))
) AS t(order_id, line_no, qty, price);
