-- Load stg_customer into dim_customer for 1 May 2026:
--   city is type 2: close the current row (valid_to = DATE '2026-05-01', is_current = false) and add a new one
--   segment is type 1: overwrite it on every row of the customer
--   new customers get a new current row. New rows start on 2026-05-01, end on 9999-12-31, and get new keys.


SELECT customer_code, city, segment, valid_from, valid_to, is_current FROM dim_customer ORDER BY customer_code, valid_from;
