CREATE TABLE customers_clean AS
SELECT customer_code, name, email, updated_at FROM (
    SELECT *, row_number() OVER (PARTITION BY customer_code ORDER BY updated_at DESC) AS rn FROM stg_customers)
WHERE rn = 1;
SELECT customer_code, name, email, updated_at FROM customers_clean ORDER BY customer_code;
