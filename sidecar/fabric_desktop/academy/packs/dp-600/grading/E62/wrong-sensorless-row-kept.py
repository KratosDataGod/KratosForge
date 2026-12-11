import json
import os
import polars as pl

raw = pl.read_csv('readings.csv')
os.makedirs('out', exist_ok=True)

medians = raw.group_by('sensor_id').agg(pl.col('temperature').median().alias('fill'))
clean = (raw.join(medians, on='sensor_id', nulls_equal=True)
             .with_columns(pl.col('temperature').is_null().alias('imputed'), pl.col('temperature').fill_null(pl.col('fill')))
             .select('sensor_id', 'reading_time', 'temperature', 'imputed'))
clean.write_parquet('out/readings_clean.parquet')
json.dump({'dropped': 0, 'imputed': int(clean['imputed'].sum()),
           'fill_values': {r['sensor_id']: r['fill'] for r in medians.iter_rows(named=True) if r['sensor_id']}},
          open('out/summary.json', 'w'))
