-- Profile stg_customers, then create customers_clean(customer_code, name, email, updated_at):
-- one row per customer code (upper case, trimmed), keeping the most recently updated row.


SELECT customer_code, name, email, updated_at FROM customers_clean ORDER BY customer_code;
