# A first job: notebook, SQL and pipeline tasks with depends_on

The orders team built a three-task job in a hurry: a notebook ingests the day's orders, a pipeline refreshes the silver tables and a SQL file builds the KPIs. All three start at once, the notebook path is wrong, the SQL task has nowhere to run and the pipeline recomputes everything every night. Fix the job definition.

## What you'll do

Configure common tasks, such as notebook, SQL query and pipeline tasks, and their dependencies in a Lakeflow Jobs task graph. You set up notebook, pipeline and SQL tasks and draw the task graph with depends_on.

## Notes

- A job's tasks list holds one entry per task. task_key names the task; other tasks use it in depends_on.
- notebook_task.notebook_path is the notebook to run. For a workspace notebook the path must be absolute and begin with a slash.
- pipeline_task.pipeline_id names an existing pipeline. full_refresh true recomputes every dataset; false or left out processes only new data.
- sql_task needs warehouse_id and one of file, query, alert or dashboard.
- depends_on lists the tasks that must finish first. Databricks runs upstream tasks first and runs as many tasks in parallel as it can, so a task with no depends_on starts at once.
- The default Run if is All succeeded: a task runs only if all its dependencies ran and succeeded.
- email_notifications.on_failure lists the addresses emailed when a run fails.

## What this run proves

- Your job definition gives each task what it needs (an absolute notebook path, a warehouse ID, an incremental pipeline refresh), chains the tasks with depends_on and emails the team on failure, in the shape the Jobs API uses, checked against a model on this PC.

## What it doesn't prove

- That the job runs or saves: no workspace, cluster or warehouse is used here, the notebooks, queries and pipelines it names don't exist on this PC, and only the fields this exercise is about are checked.
- Run if conditions other than the default, All succeeded, and other task types such as dashboard tasks.
