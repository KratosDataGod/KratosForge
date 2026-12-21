CREATE TABLE fact_sales AS
SELECT o.order_id, CAST(strftime(o.order_date, '%Y%m%d') AS INTEGER) AS date_key, o.customer_id,
       min(l.product_id) AS product_id, o.store_id, sum(l.qty) AS quantity,
       sum(l.qty * l.unit_price - l.discount) AS net_amount
FROM order_lines AS l JOIN orders AS o ON o.order_id = l.order_id GROUP BY ALL;
SELECT product_id, sum(quantity) AS units, sum(net_amount) AS net FROM fact_sales GROUP BY product_id ORDER BY product_id;
