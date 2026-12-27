# Run history: compare with a baseline

**Where the history is.** In Lakeflow Jobs, a job's **Runs** tab lists its runs with their start
time, duration and result, and shows them over time, so a run that took much longer than usual stands
out. Reading it by eye works for one job. For many jobs, export or query the runs and compare them
the same way every time.

**Pick the run to judge.** Use the latest *successful* run. A failed run often stops early, so its short
duration says nothing about how long the job takes.

**Build the baseline.**

- Use runs *before* the one you judge. A baseline that includes the latest run is partly the run itself.
- Use recent runs, for example the last 7 successful ones. Jobs grow: a baseline over months compares
  today with a job that handled much less data.
- Use the median, not the average. One unusually slow run (a busy cluster, a retry) pulls an average
  up and can hide a real regression; the median barely moves.

**Flag with a threshold.** A ratio of latest to baseline above a set limit, such as 1.5, is worth a
look. Small changes are normal.

**Window functions help.** `row_number() OVER (PARTITION BY job_name ORDER BY start_time DESC)`
numbers each job's runs from the newest, so `rn = 1` is the latest and `rn BETWEEN 2 AND 8` the seven
before it.

Your SQL is Databricks SQL, translated to DuckDB on this PC. It is checked on the exercise data, again
on runs you haven't seen, and by running it a second time.
