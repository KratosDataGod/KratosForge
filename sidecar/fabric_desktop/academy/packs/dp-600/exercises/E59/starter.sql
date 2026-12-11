-- Create all_sales(source, order_id VARCHAR, sale_date DATE, amount DECIMAL(10,2)) from both systems.
-- West's dates are MM/DD/YYYY text and its amounts are in cents.


SELECT source, order_id, sale_date, amount FROM all_sales ORDER BY sale_date, order_id;
