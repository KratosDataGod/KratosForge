CREATE OR REPLACE TABLE ops.duration_check AS
WITH ok AS (
  SELECT job_name, run_id, duration_seconds,
         row_number() OVER (PARTITION BY job_name ORDER BY start_time DESC) AS rn
  FROM ops.job_runs
  WHERE result_state = 'SUCCEEDED'
),
latest AS (
  SELECT job_name, run_id, duration_seconds FROM ok WHERE rn = 1
),
baseline AS (
  SELECT job_name, median(duration_seconds) AS baseline_seconds
  FROM ok WHERE rn BETWEEN 1 AND 7
  GROUP BY job_name
)
SELECT l.job_name,
       l.run_id AS latest_run_id,
       l.duration_seconds AS latest_seconds,
       b.baseline_seconds,
       round(l.duration_seconds / b.baseline_seconds, 2) AS ratio,
       l.duration_seconds > 1.5 * b.baseline_seconds AS regressed
FROM latest l
JOIN baseline b ON b.job_name = l.job_name;
