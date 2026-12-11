CREATE TABLE promotions (promo_id VARCHAR, product_id INTEGER, store_id INTEGER, first_day DATE, last_day DATE);
INSERT INTO promotions VALUES
    ('P1', 1, 10, DATE '2026-05-01', DATE '2026-05-03'),
    ('P2', 2, 10, DATE '2026-05-02', DATE '2026-05-02'),
    ('P3', 1, 10, DATE '2026-05-03', DATE '2026-05-04');

CREATE TABLE fact_sales (date_key INTEGER, product_id INTEGER, store_id INTEGER, quantity INTEGER);
INSERT INTO fact_sales VALUES (20260501, 1, 10, 2), (20260503, 1, 10, 1), (20260504, 1, 10, 1), (20260502, 3, 10, 4);
