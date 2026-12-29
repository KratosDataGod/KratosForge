-- March sales lines.
CREATE TABLE fact_sales (sale_id INTEGER, store_id INTEGER, amount DECIMAL(10,2));
INSERT INTO fact_sales VALUES (1, 1, 100.00), (2, 1, 100.00), (3, 1, 50.00), (4, 2, 80.00);

CREATE TABLE store_targets (store_id INTEGER, month VARCHAR, target DECIMAL(10,2));
INSERT INTO store_targets VALUES (1, '2026-02', 200.00), (1, '2026-03', 300.00), (2, '2026-02', 90.00), (2, '2026-03', 100.00);
