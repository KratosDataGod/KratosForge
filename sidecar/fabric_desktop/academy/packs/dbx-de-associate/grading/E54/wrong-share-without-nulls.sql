-- Finds the NULL key, but leaves the NULL rows out of the partition total, so the share is over 100%.
-- Find the slowest task of stage 14, how much slower it is than a typical task, and the key that made it slow.
-- A teammate wrote this. It runs, but the answer it gives sent the team after the wrong customer.
WITH slowest AS (
    SELECT partition_id, duration_s
    FROM stage_tasks
    ORDER BY duration_s DESC
    LIMIT 1
),
typical AS (
    SELECT median(duration_s) AS median_task_s
    FROM stage_tasks
),
keys AS (
    SELECT partition_id, customer_id, sum(rows) AS key_rows
    FROM partition_keys
    GROUP BY partition_id, customer_id
)
SELECT s.partition_id,
       s.duration_s AS task_s,
       round(t.median_task_s, 1) AS median_task_s,
       round(s.duration_s / t.median_task_s, 1) AS slowdown,
       coalesce(k.customer_id, '(null)') AS skewed_key,
       k.key_rows,
       round(100.0 * k.key_rows / (SELECT sum(p.rows) FROM partition_keys AS p
                                   WHERE p.partition_id = s.partition_id AND p.customer_id IS NOT NULL), 1) AS key_share_pct
FROM slowest AS s
CROSS JOIN typical AS t
JOIN keys AS k ON k.partition_id = s.partition_id
ORDER BY k.key_rows DESC
LIMIT 1;
