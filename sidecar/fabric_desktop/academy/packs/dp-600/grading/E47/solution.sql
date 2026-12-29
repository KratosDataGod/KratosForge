UPDATE dim_customer AS d SET segment = s.segment
FROM stg_customer AS s WHERE s.customer_code = d.customer_code AND s.segment <> d.segment;

CREATE TEMP TABLE changed AS
SELECT s.* FROM stg_customer AS s
LEFT JOIN dim_customer AS d ON d.customer_code = s.customer_code AND d.is_current
WHERE d.customer_code IS NULL OR d.city <> s.city;

UPDATE dim_customer AS d SET valid_to = DATE '2026-05-01', is_current = false
FROM changed AS c WHERE c.customer_code = d.customer_code AND d.is_current;

INSERT INTO dim_customer
SELECT (SELECT max(customer_sk) FROM dim_customer) + row_number() OVER (ORDER BY customer_code),
       customer_code, city, segment, DATE '2026-05-01', DATE '9999-12-31', true
FROM changed;

SELECT customer_code, city, segment, valid_from, valid_to, is_current FROM dim_customer ORDER BY customer_code, valid_from;
