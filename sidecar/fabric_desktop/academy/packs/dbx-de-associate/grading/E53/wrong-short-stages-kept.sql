-- Keeps short stages: a 12-second stage isn't worth tuning first.
SELECT stage_id,
       duration_s,
       task_max_s >= 1.5 * task_p75_s AS skewed,
       spill_disk_mb > 0 AS spilled,
       shuffle_read_mb >= 10240 OR shuffle_write_mb >= 10240 AS heavy_shuffle,
       round(task_max_s / task_p75_s, 1) AS max_vs_p75
FROM stage_metrics
WHERE duration_s >= 0
  AND (task_max_s >= 1.5 * task_p75_s
       OR spill_disk_mb > 0
       OR shuffle_read_mb >= 10240 OR shuffle_write_mb >= 10240)
ORDER BY duration_s DESC;
