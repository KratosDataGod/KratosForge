# File arrival and table update triggers

Two jobs start at the wrong times. orders_ingest polls every 5 minutes, so it runs when nothing has arrived and sometimes in the middle of the partner's burst of files. gold_refresh starts as soon as either silver table changes, so gold is built from one fresh table and one stale one. Replace the polling with a file arrival trigger and fix the table update trigger.

## What you'll do

Implement job schedules in Lakeflow Jobs, knowing the trigger types: scheduled, file arrival and table update. You start jobs from data with a file arrival trigger and a table update trigger.

## Notes

- A file arrival trigger watches a Unity Catalog volume or external location, or a subpath of one. It checks for new files about every minute.
- file_arrival.url is the location to watch, such as /Volumes/main/landing/orders/incoming/. Wildcards aren't allowed.
- wait_after_last_change_seconds starts a run only after that long with no new file. min_time_between_triggers_seconds is the least time between runs. Both are at least 60 seconds.
- A table update trigger watches tables named catalog_name.schema_name.table_name, up to 25 of them. More than 10 needs file events on the tables.
- table_update.condition is ANY_UPDATED or ALL_UPDATED.
- trigger.pause_status is UNPAUSED (the default) or PAUSED.

## What this run proves

- Your jobs start from a file arrival trigger that waits for a burst to finish and limits how often it fires, and from a table update trigger that waits for both tables, in the shape the Jobs API uses, checked against a model on this PC.

## What it doesn't prove

- That the job runs or saves: no workspace, cluster or warehouse is used here, the notebooks, queries and pipelines it names don't exist on this PC, and only the fields this exercise is about are checked.
- The volume, the tables and the permissions a trigger needs, such as READ on the location or SELECT on the tables for the job's run-as identity, or file events on the location.
