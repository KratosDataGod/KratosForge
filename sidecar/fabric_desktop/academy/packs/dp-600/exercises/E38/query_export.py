# E38: sales by category from the semantic model's OneLake export (Tables/Sales and Tables/Product, both Delta).
# Write out/sales_by_category.json: {"by_category": {category: sales}, "sales_rows": ..., "export_version": ...}
# Sales is Quantity * UnitPrice; a sale whose product isn't in Product goes under "(Blank)", as in the report.
import json
import os
import deltalake
import polars as pl
import pyarrow as pa

EXPORT = 'onelake/ContosoSales.SemanticModel/Tables'


def given():
    # Stands in for the semantic model's OneLake export: each refresh rewrites the exported tables.
    product = pa.table({'ProductKey': [1, 2, 3, 4], 'Product': ['Road bike', 'City bike', 'Helmet', 'Lock'],
                        'Category': ['Bikes', 'Bikes', 'Accessories', 'Accessories']})
    deltalake.write_deltalake(f'{EXPORT}/Product', product)
    first = {'SalesKey': [1, 2, 3, 4, 5], 'ProductKey': [1, 3, 2, 99, 4], 'Quantity': [2, 4, 1, 2, 3],
             'UnitPrice': [500.0, 25.0, 400.0, 12.5, 10.0]}
    deltalake.write_deltalake(f'{EXPORT}/Sales', pa.table(first))
    # This morning's refresh: two more sales.
    latest = {k: v + extra for (k, v), extra in zip(first.items(), ([6, 7], [1, 3], [1, 2], [500.0, 25.0]))}
    deltalake.write_deltalake(f'{EXPORT}/Sales', pa.table(latest), mode='overwrite')


given()


def read(table):
    return pl.DataFrame(deltalake.QueryBuilder().register('t', table).execute('SELECT * FROM t').read_all())

# Your code here.
