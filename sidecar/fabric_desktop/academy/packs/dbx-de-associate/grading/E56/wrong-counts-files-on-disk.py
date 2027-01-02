import json
import os
import shutil
import deltalake
import pyarrow as pa

TABLE = 'tables/events'

# What happened to this table (rebuilt on every run, so each run starts the same):
#   versions 0-11  a streaming job appended 5 events at a time: 12 small files
#   version 12     a privacy request deleted user 7's events, which rewrote every file that held one
if os.path.exists(TABLE):
    shutil.rmtree(TABLE, ignore_errors=True)  # the exercise folder only; rebuilt below
for i in range(12):
    ids = list(range(i * 5 + 1, i * 5 + 6))
    deltalake.write_deltalake(TABLE, pa.table({'event_id': ids, 'user_id': [n % 9 for n in ids],
                                               'kind': ['click'] * 5}), mode='append')
deltalake.DeltaTable(TABLE).delete('user_id = 7')

# Your work:
# 1. live_before: how many data files the current version of the table uses.
# 2. default_would_delete: how many files a VACUUM with the default retention would delete
#    (a dry run: delete nothing).
# 3. Compact the small files into as few as possible.
# 4. Remove the files no version you still need uses. In this exercise nobody needs older versions, so
#    use a retention of 0 hours (delta-rs refuses that unless you turn off its retention check).
#    Keep how many files it deleted in vacuum_deleted.
# 5. live_after: how many data files the table uses now.

dt = deltalake.DeltaTable(TABLE)
live_before = len([n for n in os.listdir(TABLE) if n.endswith('.parquet')])
default_would_delete = len(dt.vacuum(dry_run=True))
dt.optimize.compact()
vacuum_deleted = len(deltalake.DeltaTable(TABLE).vacuum(retention_hours=0, enforce_retention_duration=False,
                                                         dry_run=False))
live_after = len(deltalake.DeltaTable(TABLE).file_uris())

dt = deltalake.DeltaTable(TABLE)
report = {'live_before': live_before, 'default_would_delete': default_would_delete,
          'vacuum_deleted': vacuum_deleted, 'live_after': live_after,
          'operations': [h['operation'] for h in sorted(dt.history(), key=lambda h: h['version'])]}
os.makedirs('out', exist_ok=True)
with open('out/report.json', 'w') as f:
    json.dump(report, f, indent=2)
rows = deltalake.QueryBuilder().register('t', dt).execute('SELECT * FROM t ORDER BY event_id').read_all()
import pyarrow.parquet as pq
pq.write_table(pa.table(rows), 'out/events.parquet')
print(json.dumps(report, indent=2))
