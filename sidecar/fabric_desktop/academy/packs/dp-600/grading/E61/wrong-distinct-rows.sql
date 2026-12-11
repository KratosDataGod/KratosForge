CREATE TABLE customers_clean AS SELECT DISTINCT customer_code, name, email, updated_at FROM stg_customers;
SELECT customer_code, name, email, updated_at FROM customers_clean ORDER BY customer_code;
