CREATE TABLE stg_customers (customer_code VARCHAR, name VARCHAR, email VARCHAR, updated_at TIMESTAMP);
INSERT INTO stg_customers VALUES
    (' c001', 'Alder', 'a@example.com', TIMESTAMP '2026-01-01 09:00:00'),
    ('C001', 'Alder Co', 'alder@example.com', TIMESTAMP '2026-02-01 09:00:00'),
    ('C002', 'Birch', 'b@example.com', TIMESTAMP '2026-01-15 09:00:00'),
    ('C002', 'Birch', 'b@example.com', TIMESTAMP '2026-01-15 09:00:00'),
    ('c003 ', 'Cedar', 'c@example.com', TIMESTAMP '2026-03-01 09:00:00');
