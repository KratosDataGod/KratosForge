# Capstone: a production data pipeline, from job graph to deploy and incident

The orders team's daily job grew by hand and broke on Christmas Eve: build_silver timed out, so no report went out. You own it now. Rebuild it as a bundle that promotes cleanly from dev to prod, repair the failed run without loading bronze twice, and write the runbook notes: what regressed, against what baseline, how often the job fails, and which task caused the incident.

## What you'll do

Build one production job end to end in a bundle, then repair its failed run and read its run history. Everything is in bundle.json. The needs block says exactly what the team wants.

## The stages

1. Parameters: run_date, catalog and publish, with defaults.
2. Task graph: six tasks, each with one task type and the dependency it needs.
3. Loop: a For each task over the regions list_regions sets.
4. Retries and timeouts: each one fits the failure it is for.
5. Condition: an If/else task on the publish parameter, and the branch that publishes.
6. Schedule: every day at 05:00 Amsterdam time, with a failure email.
7. Variables: catalog and warehouse_id, with dev defaults.
8. Targets: dev, test and prod, with modes, overrides and run_as.
9. Repair: the request that reruns only what failed in run 88411.
10. Run history: the regressed task, its latest time and its baseline.
11. Health: the failure rate and the incident's root task.

Each stage is checked on its own, so you can see which stages pass.

## Notes

- A task with depends_on starts when the tasks it lists finish. Give each task the dependency on the task that produces what it reads.
- ${var.name} reads a bundle variable and is filled in at deploy time. {{job.parameters.name}}, {{tasks.key.values.name}} and {{input}} are filled in when the job runs.
- An If/else task's operand can be a job parameter. EQUAL_TO compares text.
- A repair reruns tasks with the job's current settings, and each rerun task starts from the beginning.
- For a baseline, use the successful runs before the one you judge, and their median.

## Before you start

- E35
- E36
- E37
- E38
- E39
- E42
- E46
- E47
- E50
- E51
- E52

## What this run proves

- Your bundle's job has the parameters, task graph, task types, For each loop, retries, timeout, If/else branch and schedule the needs ask for, in the shape the Jobs API and bundle docs use, checked against a model on this PC.
- Your dev, test and prod targets resolve each value through variables, with dev the default in development mode and prod in production mode from main, running as a service principal.
- Your repair request reruns only what didn't succeed, and your runbook names the regressed task, its latest and baseline times, the failure rate and the incident's root task from the run history.

## What it doesn't prove

- That the bundle validates or deploys, or that the job runs: the Databricks CLI doesn't run here, no workspace is used, the file is JSON, not YAML, and only the fields the needs are about are checked.
- What the repair does to data: no run is replayed, and each rerun task would start from the beginning.
- The Jobs UI itself: the run history here is a recording, and E51 and E52 query run history with SQL.
- Other spellings of a For each or If/else task with extra fields, and a repair written with rerun_dependent_tasks: the checks compare those as whole objects and lists.
