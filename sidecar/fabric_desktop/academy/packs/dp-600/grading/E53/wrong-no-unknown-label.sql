CREATE TABLE dim_product_flat AS
SELECT p.product_key, p.product_name, s.subcategory_name AS subcategory, c.category_name AS category, d.department_name AS department
FROM product AS p LEFT JOIN subcategory AS s ON s.subcategory_id = p.subcategory_id
LEFT JOIN category AS c ON c.category_id = s.category_id LEFT JOIN department AS d ON d.department_id = c.department_id;
SELECT product_key, product_name, subcategory, category, department FROM dim_product_flat ORDER BY product_key;
