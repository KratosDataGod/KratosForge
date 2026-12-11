# E80: maintain tables/events after the ingestion job below.
# Compact it with Z-order on customer_id and VACUUM with the default retention, then write
# out/maintenance.json: {"files_before": ..., "files_after": ..., "vacuum_removed": ...}
import json
import os
import deltalake
import polars as pl

TABLE = 'tables/events'
events = pl.read_csv('events.csv')


def snapshot(table, path):
    rows = deltalake.QueryBuilder().register('t', table).execute('SELECT * FROM t').read_all()
    pl.DataFrame(rows).write_parquet(path)


# The ingestion job: 20 small appends. Leave it as it is.
for b in range(1, 21):
    deltalake.write_deltalake(TABLE, events.filter(pl.col('batch') == b).to_arrow(), mode='append')
files_before = len(deltalake.DeltaTable(TABLE).file_uris())

# Your maintenance here.

# Keep these at the end: the checks read both snapshots.
os.makedirs('out', exist_ok=True)
snapshot(deltalake.DeltaTable(TABLE), 'out/events.parquet')
snapshot(deltalake.DeltaTable(TABLE, version=0), 'out/first_batch.parquet')
