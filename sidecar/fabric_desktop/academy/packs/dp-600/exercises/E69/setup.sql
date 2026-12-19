CREATE TABLE products (product_id INTEGER, category VARCHAR);
INSERT INTO products VALUES (1, 'Bikes'), (2, 'Bikes'), (3, 'Accessories');

CREATE TABLE sales (sale_id INTEGER, region VARCHAR, product_id INTEGER, amount DECIMAL(10,2));
INSERT INTO sales VALUES
    (1, 'North', 1, 300.00), (2, 'North', 2, 200.00), (3, 'South', 1, 450.00), (4, 'East', 2, 100.00),
    (5, 'West', 3, 900.00), (6, 'East', 3, 20.00);
