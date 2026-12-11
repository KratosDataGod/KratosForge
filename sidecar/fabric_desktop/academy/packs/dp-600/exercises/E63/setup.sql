CREATE TABLE customers (customer_id INTEGER, region VARCHAR, email VARCHAR, rating INTEGER, tier VARCHAR);
INSERT INTO customers VALUES
    (1, 'East', 'a@example.com', 5, 'Gold'), (2, 'East', NULL, NULL, NULL), (3, 'East', 'c@example.com', 3, 'Silver'),
    (4, NULL, 'd@example.com', 4, NULL), (5, 'West', NULL, 2, 'Gold');
