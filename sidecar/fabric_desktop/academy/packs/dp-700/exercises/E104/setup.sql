CREATE TABLE dim_customer AS
SELECT * FROM (VALUES (-1, 'UNKNOWN', 'Unknown customer'), (1, 'C-001', 'Ardent Foods'),
                      (2, 'C-002', 'Bellwether Cafe'), (3, 'C-003', 'Cobalt Market'))
    AS t(customer_key, customer_code, customer_name);

CREATE TABLE dim_product AS
SELECT * FROM (VALUES (-1, 'UNKNOWN', 'Unknown product'), (10, 'P-A', 'Oat milk'), (11, 'P-B', 'Espresso beans'))
    AS t(product_key, product_code, product_name);

CREATE TABLE dim_date AS
SELECT CAST(strftime(d, '%Y%m%d') AS INTEGER) AS date_key, CAST(d AS DATE) AS calendar_date
FROM generate_series(DATE '2026-07-01', DATE '2026-07-31', INTERVAL 1 DAY) AS t(d);

-- Orders as the CRM exports them: codes are typed by hand, and a sample order has no product.
CREATE TABLE stg_orders AS
SELECT * FROM (VALUES
    (1, 'C-001', 'P-A', DATE '2026-07-01', 10.00::DECIMAL(12,2)),
    (2, ' c-002', 'P-B', DATE '2026-07-02', 20.00::DECIMAL(12,2)),
    (3, 'C-003', 'p-a', DATE '2026-07-02', 30.00::DECIMAL(12,2)),
    (4, 'C-009', 'P-A', DATE '2026-07-13', 40.00::DECIMAL(12,2)),
    (5, 'C-001', NULL, DATE '2026-07-14', 50.00::DECIMAL(12,2))
) AS t(order_id, customer_code, product_code, order_date, amount);
