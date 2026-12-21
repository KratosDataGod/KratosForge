CREATE TABLE customers (customer_id INTEGER, name VARCHAR);
INSERT INTO customers VALUES (1, 'Alder'), (2, 'Birch'), (3, 'Cedar');

CREATE TABLE orders (order_id INTEGER, customer_id INTEGER, order_date DATE);
INSERT INTO orders VALUES (10, 1, DATE '2026-01-05'), (11, 1, DATE '2026-02-10'), (12, 2, DATE '2026-01-20');
