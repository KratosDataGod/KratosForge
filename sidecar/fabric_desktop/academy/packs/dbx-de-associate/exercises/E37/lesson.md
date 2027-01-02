# Branch with an if/else task and run-if rules

The orders gold job should skip the gold build on days with no orders and tell the team instead. Today the If/else task never sees the row count, both branches run every night, the lock on the gold tables stays taken whenever build_gold fails, and the on-call alert fires on the wrong nights. Make the job branch and clean up correctly.

## What you'll do

Implement control flows, such as retries and conditional tasks for branching and looping, in Lakeflow Jobs. You branch a job with an If/else task and choose Run if conditions for clean-up and alert tasks.

## Notes

- condition_task has op, left and right. op is EQUAL_TO, NOT_EQUAL, GREATER_THAN, GREATER_THAN_OR_EQUAL, LESS_THAN or LESS_THAN_OR_EQUAL.
- EQUAL_TO and NOT_EQUAL compare text. The other operators compare numbers.
- left and right can be values or references, such as a task value.
- A dependency on an If/else task can set outcome to "true" or "false". The dependent task runs only on that result.
- An If/else task needs no cluster and doesn't support retries.
- run_if is ALL_SUCCESS (the default), AT_LEAST_ONE_SUCCESS, NONE_FAILED, ALL_DONE, AT_LEAST_ONE_FAILED or ALL_FAILED.
- ALL_DONE runs after all dependencies have run, whatever their result. AT_LEAST_ONE_FAILED runs only if a dependency failed.

## What this run proves

- Your job branches with an If/else task that reads a task value, sends each branch down the right outcome, and uses Run if conditions so the clean-up always runs and the alert runs only on failure, in the shape the Jobs API uses, checked against a model on this PC.

## What it doesn't prove

- That the job runs or saves: no workspace, cluster or warehouse is used here, the notebooks, queries and pipelines it names don't exist on this PC, and only the fields this exercise is about are checked.
- How Run if treats excluded, skipped or cancelled upstream tasks: the model checks the conditions you set, not a run's states.
