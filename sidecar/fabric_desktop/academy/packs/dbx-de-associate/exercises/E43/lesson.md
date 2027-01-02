# Broken: a report task reads stale data because a dependency is missing

This morning's KPI report showed yesterday's numbers, and new customers appeared as Unknown in silver. Every task succeeded. The run history shows two tasks starting before the data they need was ready. Find the missing dependencies and fix the task graph without changing anything else.

## What you'll do

Configure common tasks, such as notebook, SQL query and pipeline tasks, and their dependencies in a Lakeflow Jobs task graph. Here you find the missing edges in a task graph from the run history.

## Notes

- depends_on lists the tasks that must finish before this one starts. Databricks runs as many tasks in parallel as it can.
- A task missing a dependency can start before its data is ready and still succeed, on stale data.
- Depend on the tasks that write what you read. A task further down the chain already waits for the tasks before it.
- Run if decides whether a task runs from its dependencies' results. It doesn't add a dependency.
- A troubleshooting fix changes what was broken and nothing else.

## What this run proves

- Your task graph makes refresh_silver wait for both ingest tasks and publish_report wait for build_kpis, and nothing else changes, in the shape the Jobs API uses, checked against a model on this PC.

## What it doesn't prove

- That the job runs or saves: no workspace, cluster or warehouse is used here, the notebooks, queries and pipelines it names don't exist on this PC, and only the fields this exercise is about are checked.
- That the report's numbers are right after the fix: no data or run history is replayed here.
