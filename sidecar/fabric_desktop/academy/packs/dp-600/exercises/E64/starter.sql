-- Create payments(id, paid_on DATE, amount DECIMAL(10,2)) from the rows that convert, and
-- payment_rejects(id, reason) for the rest. '1,200.00' is a valid amount; a missing date isn't valid.


SELECT (SELECT count(*) FROM payments) AS loaded, (SELECT sum(amount) FROM payments) AS total,
   (SELECT string_agg(CAST(id AS VARCHAR), ',' ORDER BY id) FROM payment_rejects) AS rejected;
