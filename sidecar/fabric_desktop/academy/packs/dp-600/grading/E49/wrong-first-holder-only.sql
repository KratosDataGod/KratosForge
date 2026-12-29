        CREATE TABLE bridge_customer_account AS
        SELECT min(c.customer_key) AS customer_key, a.account_key FROM stg_holders AS h
        JOIN dim_customer AS c ON lower(c.name) = lower(h.holder_name) JOIN dim_account AS a ON a.account_no = h.account_no
        GROUP BY a.account_key;
        SELECT c.name, sum(f.balance) AS balance
FROM dim_customer AS c
JOIN bridge_customer_account AS b ON b.customer_key = c.customer_key
JOIN fact_balance AS f ON f.account_key = b.account_key
GROUP BY c.name
UNION ALL
SELECT 'All accounts', sum(balance) FROM fact_balance WHERE account_key IN (SELECT account_key FROM bridge_customer_account)
ORDER BY 1;
