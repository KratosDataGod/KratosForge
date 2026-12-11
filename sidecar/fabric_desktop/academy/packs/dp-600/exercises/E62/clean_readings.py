# E62: write out/readings_clean.parquet (sensor_id, reading_time, temperature, imputed) and
# out/summary.json {"dropped": n, "imputed": n, "fill_values": {"S1": x, "S2": y}}.
# Drop rows with no sensor_id. Fill a missing temperature with that sensor's median; imputed says which rows were filled.
import json
import os
import polars as pl

raw = pl.read_csv('readings.csv')
