# Broken: a nightly job fails at task 3; repair only what failed

orders_nightly failed last night: transform_orders timed out and the two tasks after it never started, so there is no morning report. The on-call engineer drafted a repair that reruns all five tasks, which would load the day's orders and customers into bronze twice, and would hit the same timeout. Fix the job and the repair request so only what failed runs again, and finishes.

## What you'll do

Implement control flows, such as retries and conditional tasks for branching and looping, in Lakeflow Jobs. Here you repair a failed run so only what failed runs again, after fixing why it failed.

## Notes

- Repair run reruns only the unsuccessful tasks of a run and the tasks that depend on them. Tasks that succeeded aren't rerun.
- Each rerun task starts from the beginning, so output it wrote before the failure can be written twice.
- A repair request has run_id and either rerun_tasks (task keys) or rerun_all_failed_tasks; the two can't be combined.
- rerun_dependent_tasks also reruns the tasks that depend on those in rerun_tasks, even ones that succeeded.
- latest_repair_id is needed from the second repair of the same run on.
- Unsuccessful tasks are rerun with the current job and task settings, so fix the cause before you repair.
- Don't add or remove tasks or change dependencies before repairing.

## What this run proves

- Your repair request reruns the failed task and the tasks it held up, and none that succeeded, and the job's timeout is raised first so the repair can finish, using the fields of the Jobs API's repair request, checked against a model on this PC.

## What it doesn't prove

- That the job runs or saves: no workspace, cluster or warehouse is used here, the notebooks, queries and pipelines it names don't exist on this PC, and only the fields this exercise is about are checked.
- What a repair does to data the failed run had already written: each rerun task starts from the beginning.
