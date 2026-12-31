        CREATE OR REPLACE TABLE dim_customer AS
        SELECT 0 AS customer_sk, 'UNKNOWN' AS customer_code, 'Unknown' AS name, 'Unknown' AS city
        UNION ALL
        SELECT row_number() OVER (ORDER BY customer_code), customer_code, name, city FROM stg_customer;
        CREATE TABLE fact_sales AS
        SELECT s.sale_id, COALESCE(d.customer_sk, 0) AS customer_sk, s.amount
        FROM stg_sales AS s LEFT JOIN dim_customer AS d ON d.customer_code = s.customer_code;
        SELECT d.customer_sk, d.customer_code, d.city, count(f.sale_id) AS sales
FROM dim_customer AS d LEFT JOIN fact_sales AS f ON f.customer_sk = d.customer_sk
GROUP BY ALL ORDER BY d.customer_sk;
