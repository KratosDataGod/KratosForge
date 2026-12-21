 CREATE TABLE payments AS
 SELECT id, CAST(paid_on AS DATE) AS paid_on, CAST(replace(amount, ',', '') AS DECIMAL(10,2)) AS amount FROM stg_payments;
 CREATE TABLE payment_rejects (id INTEGER, reason VARCHAR);
 SELECT (SELECT count(*) FROM payments) AS loaded, (SELECT sum(amount) FROM payments) AS total,
(SELECT string_agg(CAST(id AS VARCHAR), ',' ORDER BY id) FROM payment_rejects) AS rejected;
