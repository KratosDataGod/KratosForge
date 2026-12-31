CREATE TABLE orders (order_id INTEGER, customer_id INTEGER, order_date DATE, store_id INTEGER, shipping DECIMAL(10,2));
INSERT INTO orders VALUES (1001, 1, DATE '2026-04-01', 1, 5.00), (1002, 2, DATE '2026-04-02', 2, 0.00);

CREATE TABLE order_lines (order_id INTEGER, line_no INTEGER, product_id INTEGER, qty INTEGER,
                          unit_price DECIMAL(10,2), discount DECIMAL(10,2));
INSERT INTO order_lines VALUES
    (1001, 1, 1, 2, 10.00, 0.00), (1001, 2, 2, 1, 30.00, 5.00),
    (1002, 1, 1, 1, 10.00, 0.00), (1002, 2, 3, 3, 4.00, 1.00);
