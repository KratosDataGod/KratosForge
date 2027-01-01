-- Counts 'Succeeded with failures' as a failed run, though every leaf task succeeded.
WITH finished AS (
    SELECT * FROM job_runs WHERE run_status <> 'Canceled'
),
task_failures AS (
    SELECT f.job_name, t.run_id, t.task_key
    FROM task_runs AS t
    JOIN finished AS f USING (run_id)
    WHERE t.status IN ('Failed', 'Timed Out')
),
root AS (
    SELECT job_name, task_key AS root_task
    FROM (SELECT job_name, task_key,
                 row_number() OVER (PARTITION BY job_name ORDER BY count(*) DESC, task_key) AS rn
          FROM task_failures
          GROUP BY job_name, task_key)
    WHERE rn = 1
)
SELECT f.job_name,
       count(*) AS finished_runs,
       count(*) FILTER (WHERE f.run_status IN ('Failed', 'Timed Out', 'Succeeded with failures')) AS failed_runs,
       round(100.0 * count(*) FILTER (WHERE f.run_status IN ('Failed', 'Timed Out', 'Succeeded with failures')) / count(*), 1) AS failure_rate_pct,
       (SELECT count(DISTINCT x.run_id) FROM task_failures AS x WHERE x.job_name = f.job_name) AS runs_with_failed_tasks,
       any_value(r.root_task) AS root_task,
       round(median(f.duration_min), 1) AS median_minutes
FROM finished AS f
LEFT JOIN root AS r USING (job_name)
GROUP BY f.job_name
ORDER BY failure_rate_pct DESC, f.job_name;
