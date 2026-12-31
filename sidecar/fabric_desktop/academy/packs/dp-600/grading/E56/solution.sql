CREATE TABLE monthly_balance AS
WITH last_snap AS (
    SELECT account_id, CAST(date_trunc('month', snapshot_date) AS DATE) AS month_start, balance,
           row_number() OVER (PARTITION BY account_id, date_trunc('month', snapshot_date) ORDER BY snapshot_date DESC) AS rn
    FROM account_balance)
SELECT month_start, sum(balance) AS closing_balance FROM last_snap WHERE rn = 1 GROUP BY month_start;

SELECT month_start, closing_balance FROM monthly_balance ORDER BY month_start;
