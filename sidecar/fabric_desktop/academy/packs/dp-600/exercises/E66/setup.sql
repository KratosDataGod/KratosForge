CREATE TABLE customers (customer_id INTEGER, name VARCHAR);
INSERT INTO customers VALUES (1, 'Alder'), (2, 'Birch'), (3, 'Cedar'), (4, 'Dogwood');

CREATE TABLE orders (order_id INTEGER, customer_id INTEGER, order_date DATE);
INSERT INTO orders VALUES (10, 1, DATE '2026-01-05'), (11, 1, DATE '2026-02-10'), (12, 1, DATE '2025-12-30'),
                          (13, 2, DATE '2025-06-01'), (14, 3, DATE '2026-03-03');
