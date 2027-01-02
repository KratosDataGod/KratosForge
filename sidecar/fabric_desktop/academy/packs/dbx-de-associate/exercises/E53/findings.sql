-- One row per stage worth a closer look, with what its metrics show.
-- Keep stages that ran for 60 seconds or more and have at least one finding.
--   skewed:        the slowest task took 50% or more longer than the 75th percentile task
--   spilled:       the stage spilled to disk
--   heavy_shuffle: the stage read or wrote 10 GB (10240 MB) or more of shuffle data
--   max_vs_p75:    the slowest task's duration divided by the 75th percentile's, rounded to 1 decimal
-- Columns: stage_id, duration_s, skewed, spilled, heavy_shuffle, max_vs_p75. Longest stage first.
SELECT stage_id, duration_s
FROM stage_metrics
ORDER BY stage_id;
