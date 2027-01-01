# Schedules: cron, time zone and pause

The morning sales job was given a schedule copied from a Linux crontab. It doesn't save, it's in UTC though the team works in Amsterdam, and it would start running today though the job goes live next month. Write the schedule properly.

## What you'll do

Implement job schedules in Lakeflow Jobs, knowing the trigger types: scheduled, file arrival and table update. You write a Quartz cron schedule with a time zone and pause it until go-live.

## Notes

- schedule has quartz_cron_expression, timezone_id and pause_status.
- Quartz cron fields: seconds, minutes, hours, day of month, month, day of week, and an optional year. Use ? in one of the two day fields.
- In Quartz, day of week 1 is Sunday. MON-FRI is the same as 2-6.
- timezone_id is a Java time zone ID such as Europe/Amsterdam or UTC. With a daylight saving time zone, the run keeps its local time when the clocks change.
- pause_status is UNPAUSED (the default) or PAUSED.
- Databricks keeps at least 10 seconds between runs of a scheduled job, whatever the cron expression says.

## What this run proves

- Your job's schedule has a Quartz cron expression for 06:30 on weekdays, an Amsterdam time zone and a paused status, in the shape the Jobs API uses, checked against a model on this PC.

## What it doesn't prove

- That the job runs or saves: no workspace, cluster or warehouse is used here, the notebooks, queries and pipelines it names don't exist on this PC, and only the fields this exercise is about are checked.
- When runs would start: the model compares your expression with known good spellings and doesn't run a Quartz scheduler, so another valid spelling may be marked wrong.
