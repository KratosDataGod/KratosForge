    UPDATE dim_customer AS d SET city = s.city, name = s.name
    FROM stg_customer AS s WHERE s.customer_code = d.customer_code;

    INSERT INTO dim_customer
    SELECT (SELECT max(customer_sk) FROM dim_customer) + row_number() OVER (ORDER BY s.customer_code),
           s.customer_code, s.name, s.city
    FROM stg_customer AS s
    WHERE NOT EXISTS (SELECT 1 FROM dim_customer AS d WHERE d.customer_code = s.customer_code);

    CREATE TABLE fact_sales AS
    SELECT s.sale_id, COALESCE(d.customer_sk, 0) AS customer_sk, s.amount
    FROM stg_sales AS s LEFT JOIN dim_customer AS d ON d.customer_code = s.customer_code;

    SELECT d.customer_sk, d.customer_code, d.city, count(f.sale_id) AS sales
FROM dim_customer AS d LEFT JOIN fact_sales AS f ON f.customer_sk = d.customer_sk
GROUP BY ALL ORDER BY d.customer_sk;
