# Delta maintenance: compaction, vacuum and file counts

**Why a small table gets slow.** Every write to a Delta table adds data files. A stream that appends a
few rows at a time makes many small files, and reading many small files is slower than reading a few
large ones.

**Live files and files on disk.** A delete, an update or a compaction writes new files and marks the
old ones as removed in the transaction log, but doesn't delete them, so older versions can still be
read (time travel). The files the current version uses are the *live* files. The folder also holds
files only older versions use.

**OPTIMIZE (compaction).** Rewrites small files into fewer, larger ones in a new version. The rows don't
change. The replaced files stay on disk.

**VACUUM.** Deletes data files that the table no longer references and that are older than the
retention threshold.

- The default retention is 7 days (the table property `delta.deletedFileRetentionDuration`). Files
  minutes old are kept, so a VACUUM right after OPTIMIZE seems to do nothing.
- After VACUUM, you can't time travel to versions older than the retention period.
- Databricks refuses a retention shorter than the check allows unless
  `spark.databricks.delta.retentionDurationCheck.enabled` is false. Only do that when nothing reads or
  writes the table for longer than the retention you use.
- `VACUUM table_name DRY RUN` lists what would be deleted without deleting it.

**Order matters.** Compact first, then vacuum: a vacuum run before compaction can't delete the files
compaction is about to replace.

**Predictive optimization.** On Unity Catalog managed tables, predictive optimization runs OPTIMIZE,
VACUUM and ANALYZE for you. It only supports managed tables, and its VACUUM follows
`delta.deletedFileRetentionDuration`.

On this PC you use delta-rs from Python: `dt.optimize.compact()`, and
`dt.vacuum(retention_hours=..., enforce_retention_duration=..., dry_run=...)`, which returns the files
it deleted (or would delete). delta-rs has its own 7-day check, so a 0-hour retention needs
`enforce_retention_duration=False`. Check reads the table's log, your report and the snapshot.
