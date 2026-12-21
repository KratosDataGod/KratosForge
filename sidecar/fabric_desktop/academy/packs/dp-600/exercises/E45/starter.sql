-- Create fact_sales at the grain of one order line, with:
--   order_id, line_no, date_key (INTEGER yyyymmdd), customer_id, product_id, store_id, quantity, net_amount
-- net_amount is quantity * unit_price - discount. The shipping fee belongs to the order, not to a line.


SELECT product_id, sum(quantity) AS units, sum(net_amount) AS net FROM fact_sales GROUP BY product_id ORDER BY product_id;
