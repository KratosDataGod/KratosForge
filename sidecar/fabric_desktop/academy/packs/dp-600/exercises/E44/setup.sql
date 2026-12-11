CREATE TABLE products (product_id INTEGER, product_name VARCHAR, source_category VARCHAR);
INSERT INTO products VALUES
    (1, 'Road 200', 'Bikes'), (2, 'City 100', 'bike '), (3, 'Trail 300', 'Road Bikes'), (4, 'Aero', 'HELMETS'),
    (5, 'Kids', 'helmet'), (6, 'Stand', 'Kickstand'), (7, 'Mystery box', NULL), (8, 'D-lock', ' lock');

-- Kept by merchandising: one row per known spelling, already lower case and trimmed.
CREATE TABLE category_map (source_key VARCHAR, category VARCHAR);
INSERT INTO category_map VALUES
    ('bike', 'Bikes'), ('bikes', 'Bikes'), ('road bikes', 'Bikes'), ('helmet', 'Helmets'), ('helmets', 'Helmets'),
    ('lock', 'Accessories');
