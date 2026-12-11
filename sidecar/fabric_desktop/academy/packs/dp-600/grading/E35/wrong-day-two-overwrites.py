import os
import deltalake
import polars as pl

TABLE = 'tables/orders'
SCHEMA = {'order_id': pl.Int64, 'order_date': pl.Date, 'amount': pl.Float64}

def snapshot(table, path):
    rows = deltalake.QueryBuilder().register('t', table).execute('SELECT * FROM t').read_all()
    pl.DataFrame(rows).write_parquet(path)

day1 = pl.read_csv('orders_day1.csv', schema_overrides=SCHEMA)
deltalake.write_deltalake(TABLE, day1.to_arrow(), mode='append')

day2 = pl.read_csv('orders_day2.csv', infer_schema=False)
typed = day2.with_columns(pl.col('order_id').cast(pl.Int64), pl.col('order_date').str.to_date(),
                          pl.col('amount').cast(pl.Float64, strict=False))

rejected = day2.filter(typed['amount'].is_null())
good = typed.filter(pl.col('amount').is_not_null())
deltalake.write_deltalake(TABLE, good.to_arrow(), mode='overwrite', schema_mode='overwrite')

os.makedirs('out', exist_ok=True)
rejected.write_csv('out/rejected.csv')
snapshot(deltalake.DeltaTable(TABLE), 'out/orders.parquet')
