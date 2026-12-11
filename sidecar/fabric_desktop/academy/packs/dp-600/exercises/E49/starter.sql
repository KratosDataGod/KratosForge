    -- Create bridge_customer_account(customer_key, account_key) from stg_holders:
    -- one row per customer and account. Names may differ in case from dim_customer.


    SELECT c.name, sum(f.balance) AS balance
FROM dim_customer AS c
JOIN bridge_customer_account AS b ON b.customer_key = c.customer_key
JOIN fact_balance AS f ON f.account_key = b.account_key
GROUP BY c.name
UNION ALL
SELECT 'All accounts', sum(balance) FROM fact_balance WHERE account_key IN (SELECT account_key FROM bridge_customer_account)
ORDER BY 1;
