import json
import os
import polars as pl

raw = pl.read_csv('readings.csv')
os.makedirs('out', exist_ok=True)

kept = raw.filter(pl.col('sensor_id').is_not_null())
clean = (kept.with_columns(pl.col('temperature').is_null().alias('imputed'), pl.col('temperature').fill_null(0.0))
             .select('sensor_id', 'reading_time', 'temperature', 'imputed'))
clean.write_parquet('out/readings_clean.parquet')
json.dump({'dropped': raw.height - kept.height, 'imputed': int(clean['imputed'].sum()),
           'fill_values': {'S1': 0.0, 'S2': 0.0}}, open('out/summary.json', 'w'))
