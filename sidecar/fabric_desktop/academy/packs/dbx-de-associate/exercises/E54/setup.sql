-- Stage 14 of the nightly_orders job: the join of silver.orders with silver.customers on customer_id.
-- Recorded from one run and made up for this lab, the same every time.
-- stage_tasks: one row per task, as the stage page's task table showed it (seconds, MB).
CREATE TABLE stage_tasks AS
SELECT i AS task_id,
       i AS partition_id,
       CASE WHEN i = 117 THEN 412.0 ELSE 18.0 + ((i * 37) % 9) * 0.5 END AS duration_s,
       CASE WHEN i = 117 THEN 2480.0 ELSE 120.0 + (i * 13) % 20 END AS shuffle_read_mb,
       CASE WHEN i = 117 THEN 10125000 ELSE 15000 + (i * 7) % 900 END AS records
FROM range(0, 200) AS t(i);

-- partition_keys: a count of the join's input rows per shuffle partition and customer_id, saved by the
-- team with a groupBy on the same key. customer_id is NULL for orders placed without an account.
CREATE TABLE partition_keys AS
SELECT p AS partition_id,
       printf('C-%06d', p * 1000 + k) AS customer_id,
       CAST(3000 + ((p * 31 + k * 17) % 900) AS BIGINT) AS rows
FROM range(0, 200) AS a(p), range(1, 4) AS b(k);
INSERT INTO partition_keys VALUES
    (117, NULL, 9800000),
    (117, 'C-117004', 310000);
