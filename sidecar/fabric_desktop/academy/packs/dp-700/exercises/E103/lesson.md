# Broken: door alerts in the wrong five-minute window

The cold-store alert reads gold_door_windows: per door, how often it opened in each five-minute window and the longest opening. The night shift says a long opening at 10:04 was reported at 10:05, and door D2 shows openings it didn't have. The job is the SQL in your workspace.

## What you'll do

Diagnose why a tumbling-window count puts events in the wrong window or in two, repair the window on event time with a half-open boundary, and count each event once.

## Symptom

D1's longest opening in the 10:00 window is 45 s, though it was open 90 s from 10:04:50, and D2's opening at 10:05:00 is counted in two windows.

## Before you start

- LM-15
- E43

## What this run proves

- Your repaired job ran on this PC with DuckDB and gold_door_windows has the right openings and longest opening for each door and window.
- Each (window_start, door_id) appears once, and door_events is unchanged.

## What it doesn't prove

- The same window in an eventstream or in KQL with bin(), where late events need a watermark or an update policy.
- Events that arrive after a window has already been reported, which need the window recomputed (C2 covers that).
