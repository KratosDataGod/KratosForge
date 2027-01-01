-- E51: which jobs got slower? ops.job_runs holds each job's runs, recorded from the run history.
-- Build ops.duration_check with one row per job:
--   job_name, latest_run_id, latest_seconds, baseline_seconds, ratio, regressed
-- where:
--   * the latest run is the job's most recent SUCCEEDED run;
--   * the baseline is the median duration of the 7 SUCCEEDED runs before it (fewer if the job has fewer);
--   * ratio is latest_seconds / baseline_seconds, rounded to 2 decimal places;
--   * regressed is true when the latest run took more than 1.5 times the baseline.
-- Failed runs stop early, so their durations say nothing about how long the job takes.
-- Running your SQL again must leave the same table.

SELECT job_name, run_id, start_time, duration_seconds, result_state
FROM ops.job_runs
ORDER BY job_name, start_time DESC;
