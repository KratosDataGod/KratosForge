# Job parameters and task values between tasks

The orders job was tested on 15 January and still says 2026-01-15 in three places, so every night it reloads that day. The validation notebook also needs the number of rows the ingest notebook loaded, and today it gets a reference that resolves to nothing. Make the job pass the run date and the row count properly.

## What you'll do

Configure common tasks, such as notebook, SQL query and pipeline tasks, and their dependencies in a Lakeflow Jobs task graph. You set a job parameter from a dynamic value and pass a task value from one task to the next.

## Notes

- Job parameters (parameters: name and default) apply to the whole run. A default can be a dynamic value reference.
- `{{job.start_time.iso_date}}` is the date the run started. A task reads a job parameter with `{{job.parameters.<name>}}`.
- In a Python notebook, `dbutils.jobs.taskValues.set(key, value)` sets a task value. Its JSON form can't exceed 48 KiB.
- A later task reads it with `{{tasks.<task_key>.values.<key>}}`. Databricks recommends this reference over dbutils.jobs.taskValues.get.
- notebook_task.base_parameters are the notebook's parameters for each run, and they can hold references.

## What this run proves

- Your job reads the run date from a job parameter whose default is the run's start date, and passes the ingest task's row_count task value to the validation task with a {{tasks...values...}} reference, after ingest finishes, checked against a model on this PC.

## What it doesn't prove

- That the job runs or saves: no workspace, cluster or warehouse is used here, the notebooks, queries and pipelines it names don't exist on this PC, and only the fields this exercise is about are checked.
- That the notebooks call dbutils.jobs.taskValues.set or read their parameters: no notebook runs here.
