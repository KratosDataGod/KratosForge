# Run history: compare with a baseline

**Where the history is.** In Lakeflow Jobs, a job's **Runs** tab has a matrix view and a list view.
The matrix view shows the history of runs, task by task; hover over a bar in the *Run total duration*
row to see a run's start time, duration and status. The list view shows each run's start time, run id,
trigger, duration and status. If you set an expected completion time, the matrix view warns when a run
takes longer. Databricks keeps job run history for up to 60 days. Reading it by eye works for one job;
for many jobs, query the runs and compare them the same way every time.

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
