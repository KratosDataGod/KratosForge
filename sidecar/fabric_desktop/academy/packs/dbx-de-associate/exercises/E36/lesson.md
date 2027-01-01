# Retries and timeouts that match the failure

The partner feed job fails in three different ways. The partner's API has short outages, and the job retries it at once, three times in a row, while it's still down. The schema check is set to retry forever when the partner changes the layout. And the silver load sometimes hangs all night. Give each task retries and a timeout that match how it fails.

## What you'll do

Implement control flows, such as retries and conditional tasks for branching and looping, in Lakeflow Jobs. You match each task's retries and timeout to the way it fails.

## Notes

- max_retries: how many times to retry a failed run of the task. 0 never retries (the default); -1 retries forever.
- min_retry_interval_millis: the least time, in milliseconds, between the start of the failed run and the retry. Without it, a failed run is retried at once.
- timeout_seconds: a timeout for each run of the task, in seconds. 0 means no timeout.
- retry_on_timeout: whether a run that timed out is retried. It's false by default.
- Retry what can succeed next time, like a short outage. Don't retry what needs a person.

## What this run proves

- Your job gives each task the retry and timeout settings its failure needs (retries spaced out for a short outage, no retries for a failure a person must fix, a timeout that's retried for a hang), using the Jobs API's task fields, checked against a model on this PC.

## What it doesn't prove

- That the job runs or saves: no workspace, cluster or warehouse is used here, the notebooks, queries and pipelines it names don't exist on this PC, and only the fields this exercise is about are checked.
- How long a retry or a timeout really takes, or what the notebooks do when they run again.
