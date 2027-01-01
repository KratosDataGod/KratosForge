# Pipeline health: statuses, blockers and failure rates

Three jobs' run history has been exported from Lakeflow Jobs. A dashboard says hourly_clicks is healthy, but the clicks team says sessions go missing every few hours. Build an honest health report.

## What you'll do

Interpret job and task statuses, find the upstream task that blocks a job, and track run times and failure rates.

## How Lakeflow Jobs sets a run's status

A run's status comes from its leaf tasks, the tasks that nothing depends on:

| Run status | Meaning |
| --- | --- |
| Succeeded | All tasks succeeded. |
| Succeeded with failures | Some tasks failed, but every leaf task succeeded. |
| Failed | One or more leaf tasks failed. |
| Timed Out | The run took too long and was stopped. |
| Canceled | The run was canceled, for example by a user. |

## Task statuses and Run if

Each task has a Run if condition. The default, All succeeded, runs the task only when every dependency succeeded; otherwise the task is marked Upstream failed and doesn't run. All done runs the task whatever its dependencies did, which suits cleanup and notification tasks, and is why a run can end Succeeded with failures.

In the UI, the matrix view on a job's Runs tab shows each run and each task's status in color, and a run's task graph shows which task failed first. In this lab the same statuses are in two tables: `job_runs` and `task_runs`.

## What to report

For each job: finished runs (leave out Canceled), failed runs (Failed or Timed Out), the failure rate, how many finished runs had a task that failed or timed out, the task that most often failed or timed out, and the median run time.

## What this run proves

- Your query reads recorded job and task statuses the way Lakeflow Jobs defines them: canceled runs left out, Timed Out counted as a failure, Succeeded with failures counted as a success whose tasks still failed, and Upstream failed tasks never blamed as the cause. Checked by running it with DuckDB on this PC.
- The job_runs and task_runs tables are as they were.

## What it doesn't prove

- Using the Jobs UI itself: the matrix view, the run's task graph or the Finished runs count graph. The statuses here are a recording.
- Repairing a run or changing a task's Run if condition.
