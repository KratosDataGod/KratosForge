CREATE TABLE dim_product (product_id INTEGER, product_name VARCHAR);
INSERT INTO dim_product VALUES (1, 'Road 200'), (2, NULL), (NULL, 'bad row');

CREATE TABLE fact_sales (sale_id INTEGER, product_id INTEGER, amount DECIMAL(10,2));
INSERT INTO fact_sales VALUES (1, 1, 10.00), (2, 2, 20.00), (3, 7, 5.00), (4, NULL, 8.00), (5, 8, 3.00), (6, 7, 4.00);
