-- E111: one row per stage: stage_id, tasks, median_ms, max_ms, skew_ratio (max / median, 1 decimal)
-- and skewed (skew_ratio of 5 or more), ordered by stage_id.
SELECT * FROM spark.tasks;
