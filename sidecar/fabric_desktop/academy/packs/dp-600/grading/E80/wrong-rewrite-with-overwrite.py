import json
import os
import deltalake
import polars as pl

TABLE = 'tables/events'
events = pl.read_csv('events.csv')

def snapshot(table, path):
    rows = deltalake.QueryBuilder().register('t', table).execute('SELECT * FROM t').read_all()
    pl.DataFrame(rows).write_parquet(path)

for b in range(1, 21):
    deltalake.write_deltalake(TABLE, events.filter(pl.col('batch') == b).to_arrow(), mode='append')
files_before = len(deltalake.DeltaTable(TABLE).file_uris())

rows = deltalake.QueryBuilder().register('t', deltalake.DeltaTable(TABLE)).execute('SELECT * FROM t ORDER BY customer_id').read_all()
deltalake.write_deltalake(TABLE, rows, mode='overwrite')
removed = deltalake.DeltaTable(TABLE).vacuum(dry_run=False)

files_after = len(deltalake.DeltaTable(TABLE).file_uris())
os.makedirs('out', exist_ok=True)
json.dump({'files_before': files_before, 'files_after': files_after, 'vacuum_removed': len(removed)},
          open('out/maintenance.json', 'w'), indent=2)
snapshot(deltalake.DeltaTable(TABLE), 'out/events.parquet')
snapshot(deltalake.DeltaTable(TABLE, version=0), 'out/first_batch.parquet')
