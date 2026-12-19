CREATE TABLE department (department_id INTEGER, department_name VARCHAR);
INSERT INTO department VALUES (1, 'Sports');
CREATE TABLE category (category_id INTEGER, category_name VARCHAR, department_id INTEGER);
INSERT INTO category VALUES (10, 'Bikes', 1), (11, 'Gear', 1);
CREATE TABLE subcategory (subcategory_id INTEGER, subcategory_name VARCHAR, category_id INTEGER);
INSERT INTO subcategory VALUES (100, 'Road', 10), (101, 'Helmets', 11), (102, 'Gloves', 11);
CREATE TABLE product (product_key INTEGER, product_name VARCHAR, subcategory_id INTEGER);
INSERT INTO product VALUES (1, 'Road 200', 100), (2, 'Aero', 101), (3, 'Unlisted', NULL), (4, 'Orphan', 999), (5, 'Winter', 102);
