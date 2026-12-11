UPDATE dim_customer AS d SET segment = s.segment FROM stg_customer AS s WHERE s.customer_code = d.customer_code;
INSERT INTO dim_customer
SELECT (SELECT max(customer_sk) FROM dim_customer) + row_number() OVER (ORDER BY s.customer_code),
       s.customer_code, s.city, s.segment, DATE '2026-05-01', DATE '9999-12-31', true
FROM stg_customer AS s LEFT JOIN dim_customer AS d ON d.customer_code = s.customer_code AND d.is_current
WHERE d.customer_code IS NULL OR d.city <> s.city;
SELECT customer_code, city, segment, valid_from, valid_to, is_current FROM dim_customer ORDER BY customer_code, valid_from;
