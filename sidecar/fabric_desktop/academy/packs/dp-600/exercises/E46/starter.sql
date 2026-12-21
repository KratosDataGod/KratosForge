    -- 1. Apply stg_customer to dim_customer: update cities, and add new codes with the next keys
    --    (in customer_code order). Existing customers keep their keys.
    -- 2. Create fact_sales(sale_id, customer_sk, amount) from stg_sales. A code the dimension doesn't
    --    know, or no code, gets the Unknown member, key 0.


    SELECT d.customer_sk, d.customer_code, d.city, count(f.sale_id) AS sales
FROM dim_customer AS d LEFT JOIN fact_sales AS f ON f.customer_sk = d.customer_sk
GROUP BY ALL ORDER BY d.customer_sk;
