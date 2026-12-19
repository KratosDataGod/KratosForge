CREATE TABLE fact_sales (order_id INTEGER, line_no INTEGER, sale_date DATE, store_id INTEGER, amount DECIMAL(10,2));
INSERT INTO fact_sales VALUES
    (1, 1, DATE '2025-01-10', 1, 10.00), (1, 2, DATE '2025-01-10', 1, 30.00), (2, 1, DATE '2025-01-20', 1, 20.00),
    (3, 1, DATE '2026-01-05', 1, 50.00), (4, 1, DATE '2026-01-06', 2, 40.00), (4, 2, DATE '2026-01-06', 2, 20.00),
    (5, 1, DATE '2026-02-01', 2, 15.00);
