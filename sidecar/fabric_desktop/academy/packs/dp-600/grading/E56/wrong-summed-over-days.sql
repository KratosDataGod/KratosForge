CREATE TABLE monthly_balance AS
SELECT CAST(date_trunc('month', snapshot_date) AS DATE) AS month_start, sum(balance) AS closing_balance
FROM account_balance GROUP BY ALL;
SELECT month_start, closing_balance FROM monthly_balance ORDER BY month_start;
