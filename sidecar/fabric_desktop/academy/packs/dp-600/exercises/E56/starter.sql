-- Create monthly_balance(month_start DATE, closing_balance): for each month, the sum over accounts of each
-- account's balance on its last snapshot in that month. Account 1 has no snapshot on 28 February.


SELECT month_start, closing_balance FROM monthly_balance ORDER BY month_start;
