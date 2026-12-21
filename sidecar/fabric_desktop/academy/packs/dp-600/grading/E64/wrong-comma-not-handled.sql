 CREATE TEMP TABLE converted AS
 SELECT id, TRY_CAST(paid_on AS DATE) AS paid_on, TRY_CAST(amount AS DECIMAL(10,2)) AS amount FROM stg_payments;
 CREATE TABLE payments AS SELECT * FROM converted WHERE paid_on IS NOT NULL AND amount IS NOT NULL;
 CREATE TABLE payment_rejects AS SELECT id, 'bad value' AS reason FROM converted WHERE paid_on IS NULL OR amount IS NULL;
 SELECT (SELECT count(*) FROM payments) AS loaded, (SELECT sum(amount) FROM payments) AS total,
(SELECT string_agg(CAST(id AS VARCHAR), ',' ORDER BY id) FROM payment_rejects) AS rejected;
