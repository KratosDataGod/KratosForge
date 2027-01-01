-- One row per job: its health over the recorded runs.
--   finished_runs:          runs that ran to an end; a Canceled run doesn't count
--   failed_runs:            finished runs whose status is Failed or Timed Out
--   failure_rate_pct:       100 * failed_runs / finished_runs, rounded to 1 decimal
--   runs_with_failed_tasks: finished runs in which at least one task ended Failed or Timed Out
--   root_task:              the task that most often ended Failed or Timed Out in finished runs
--                           (alphabetical first on a tie; NULL when no task ever did)
--   median_minutes:         the median duration_min of finished runs, rounded to 1 decimal
-- Highest failure rate first, then job_name.
SELECT job_name, count(*) AS runs
FROM job_runs
GROUP BY job_name
ORDER BY job_name;
