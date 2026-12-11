CREATE TABLE sales_products (sku VARCHAR, product_name VARCHAR, category VARCHAR);
INSERT INTO sales_products VALUES ('SKU-001', 'Road 200', 'Bikes'), ('SKU-002', 'Helmet', 'Accessories');

CREATE TABLE inventory_items (item_code VARCHAR, description VARCHAR, category_code VARCHAR);
INSERT INTO inventory_items VALUES ('001', 'ROAD 200 COMPLETE', 'B'), ('002', 'HELMET', 'A'), ('003', 'Pump', 'A');

CREATE TABLE category_codes (category_code VARCHAR, category VARCHAR);
INSERT INTO category_codes VALUES ('A', 'Accessories'), ('B', 'Bikes');

CREATE TABLE fact_sales (sku VARCHAR, units INTEGER);
INSERT INTO fact_sales VALUES ('SKU-001', 3), ('SKU-002', 5), ('SKU-001', 1);

CREATE TABLE fact_inventory (item_code VARCHAR, on_hand INTEGER);
INSERT INTO fact_inventory VALUES ('001', 10), ('002', 20), ('003', 7);
