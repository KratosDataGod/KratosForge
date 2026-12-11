CREATE TABLE dim_customer (customer_sk INTEGER, customer_code VARCHAR, name VARCHAR, city VARCHAR);
INSERT INTO dim_customer VALUES (0, 'UNKNOWN', 'Unknown', 'Unknown'), (1, 'C002', 'Birch Ltd', 'Albany'),
                                (2, 'C001', 'Alder Co', 'Boston');

CREATE TABLE stg_customer (customer_code VARCHAR, name VARCHAR, city VARCHAR);
INSERT INTO stg_customer VALUES ('C001', 'Alder Co', 'Boston'), ('C002', 'Birch Ltd', 'Denver'),
                                ('C004', 'Dogwood Inc', 'Austin'), ('C003', 'Cedar LLC', 'Seattle');

CREATE TABLE stg_sales (sale_id INTEGER, customer_code VARCHAR, amount DECIMAL(10,2));
INSERT INTO stg_sales VALUES (1, 'C001', 10.00), (2, 'C003', 20.00), (3, 'C999', 5.00), (4, NULL, 7.00),
                             (5, 'C002', 12.00);
