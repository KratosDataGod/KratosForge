UPDATE dim_customer AS d SET segment = s.segment, city = s.city FROM stg_customer AS s WHERE s.customer_code = d.customer_code;
INSERT INTO dim_customer
SELECT (SELECT max(customer_sk) FROM dim_customer) + row_number() OVER (ORDER BY customer_code),
       customer_code, city, segment, DATE '2026-05-01', DATE '9999-12-31', true
FROM stg_customer AS s WHERE NOT EXISTS (SELECT 1 FROM dim_customer AS d WHERE d.customer_code = s.customer_code);
SELECT customer_code, city, segment, valid_from, valid_to, is_current FROM dim_customer ORDER BY customer_code, valid_from;
