CREATE TABLE dim_product (product_key INTEGER, product_name VARCHAR, category VARCHAR);
INSERT INTO dim_product VALUES (1, 'Road 200', 'Bikes'), (2, 'Trail 300', 'Bikes'), (3, 'Helmet', 'Accessories');

CREATE TABLE dim_store (store_key INTEGER, store_name VARCHAR, region VARCHAR);
INSERT INTO dim_store VALUES (10, 'Harbor', 'North'), (20, 'Market', 'South');

CREATE TABLE fact_sales (sale_id INTEGER, date_key INTEGER, product_key INTEGER, store_key INTEGER,
                         quantity INTEGER, unit_price DECIMAL(10,2));
INSERT INTO fact_sales VALUES
    (1, 20260101, 1, 10, 2, 500.00), (2, 20260101, 2, 20, 1, 800.00), (3, 20260102, 3, 10, 4, 25.00),
    (4, 20260102, 1, 20, 1, 500.00), (5, 20260103, 9, 10, 3, 15.00);
