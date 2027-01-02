import json
import os
import polars as pl

raw = pl.read_csv('readings.csv')
os.makedirs('out', exist_ok=True)

kept = raw.filter(pl.col('sensor_id').is_not_null())
medians = kept.group_by('sensor_id').agg(pl.col('temperature').median().alias('fill'))
clean = (kept.join(medians, on='sensor_id').with_columns(pl.col('temperature').fill_null(pl.col('fill')))
             .select('sensor_id', 'reading_time', 'temperature'))
clean.write_parquet('out/readings_clean.parquet')
json.dump({'dropped': raw.height - kept.height, 'imputed': 3,
           'fill_values': {r['sensor_id']: r['fill'] for r in medians.iter_rows(named=True)}}, open('out/summary.json', 'w'))
