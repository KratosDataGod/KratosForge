CREATE TABLE customers_clean AS
SELECT customer_code, name, email, updated_at FROM (
    SELECT upper(trim(customer_code)) AS customer_code, name, email, updated_at,
           row_number() OVER (PARTITION BY upper(trim(customer_code)) ORDER BY updated_at) AS rn
    FROM stg_customers)
WHERE rn = 1;
SELECT customer_code, name, email, updated_at FROM customers_clean ORDER BY customer_code;
