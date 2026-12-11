CREATE TABLE dim_date AS
SELECT CAST(strftime(d, '%Y%m%d') AS INTEGER) AS date_key, CAST(d AS DATE) AS date, strftime(d, '%Y-%m') AS month_label
FROM range(TIMESTAMP '2025-12-01', TIMESTAMP '2026-03-01', INTERVAL 1 DAY) AS t(d);

CREATE TABLE fact_orders (order_id INTEGER, order_date_key INTEGER, ship_date_key INTEGER, due_date_key INTEGER,
                          amount DECIMAL(10,2));
INSERT INTO fact_orders VALUES
    (1, 20251230, 20260102, 20260105, 100.00), (2, 20251231, 20260108, 20260105, 50.00),
    (3, 20260110, 20260111, 20260115, 70.00), (4, 20260131, 20260203, 20260202, 30.00),
    (5, 20260205, 20260206, 20260210, 20.00);
