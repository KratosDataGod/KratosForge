# E35: land orders_day1.csv and orders_day2.csv in the Delta table tables/orders.
#   order_id: whole number, order_date: date, amount: Float64. Day 2 adds a channel column.
#   Rows whose amount isn't a number go to out/rejected.csv, not into the table.
import os
import deltalake
import polars as pl

TABLE = 'tables/orders'


def snapshot(table, path):
    rows = deltalake.QueryBuilder().register('t', table).execute('SELECT * FROM t').read_all()
    pl.DataFrame(rows).write_parquet(path)


# Your code here.

# Keep this at the end: the checks read the snapshot.
os.makedirs('out', exist_ok=True)
snapshot(deltalake.DeltaTable(TABLE), 'out/orders.parquet')
