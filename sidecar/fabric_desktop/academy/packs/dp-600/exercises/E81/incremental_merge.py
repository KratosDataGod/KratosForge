# E81: bring tables/dim_customer up to date from the CRM table's change data feed, with one MERGE.
# Read from state['last_version'] + 1, save the new last_version in state.json, and write
# out/summary.json: {"from_version", "to_version", "inserted", "updated", "deleted"}.
import json
import os
import deltalake
import polars as pl
import pyarrow as pa

SOURCE, TARGET = 'tables/crm_customers', 'tables/dim_customer'

def snapshot(table, path):
    rows = deltalake.QueryBuilder().register('t', table).execute('SELECT * FROM t').read_all()
    pl.DataFrame(rows).write_parquet(path)


def given():
    # The CRM's table (change data feed on) and last night's copy of it in the lakehouse.
    first = pa.table({'customer_id': [1, 2, 3, 4, 5], 'name': ['Alder', 'Birch', 'Cedar', 'Dogwood', 'Elm'],
                      'city': ['Austin', 'Boston', 'Chicago', 'Denver', 'El Paso'],
                      'segment': ['Retail', 'Retail', 'Wholesale', 'Retail', 'Wholesale']})
    deltalake.write_deltalake(SOURCE, first, configuration={'delta.enableChangeDataFeed': 'true'})
    deltalake.write_deltalake(TARGET, first)
    json.dump({'last_version': 0}, open('state.json', 'w'))
    # Today's changes in the CRM, three commits.
    src = deltalake.DeltaTable(SOURCE)
    src.merge(pa.table({'customer_id': [2, 6], 'name': ['Birch', 'Fir'], 'city': ['Baltimore', 'Fresno'],
                        'segment': ['Retail', 'Retail']}), 't.customer_id = s.customer_id', source_alias='s',
              target_alias='t').when_matched_update_all().when_not_matched_insert_all().execute()
    deltalake.DeltaTable(SOURCE).delete('customer_id = 3')
    deltalake.DeltaTable(SOURCE).update(predicate='customer_id = 2', updates={'city': "'Buffalo'"})
    deltalake.DeltaTable(SOURCE).update(predicate='customer_id = 4', updates={'segment': "'Wholesale'"})


given()
state = json.load(open('state.json'))

# Your code here.

# Keep this at the end: the checks read the snapshot.
os.makedirs('out', exist_ok=True)
snapshot(deltalake.DeltaTable(TARGET), 'out/dim_customer.parquet')
