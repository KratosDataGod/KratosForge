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

latest = deltalake.DeltaTable(SOURCE).version()
changes = pl.DataFrame(deltalake.DeltaTable(SOURCE).load_cdf(starting_version=state['last_version'] + 1).read_all())
changes = changes.filter(pl.col('_change_type') != 'update_preimage')
# A key can change more than once: keep its last change.
last = changes.sort('_commit_version').unique('customer_id', keep='first')

target_keys = set(pl.DataFrame(deltalake.QueryBuilder().register('t', deltalake.DeltaTable(TARGET))
                               .execute('SELECT customer_id FROM t').read_all())['customer_id'])
deletes = last.filter(pl.col('_change_type') == 'delete')['customer_id']
upserts = last.filter(pl.col('_change_type') != 'delete')['customer_id']
summary = {'from_version': state['last_version'] + 1, 'to_version': latest,
           'inserted': sum(1 for k in upserts if k not in target_keys),
           'updated': sum(1 for k in upserts if k in target_keys),
           'deleted': sum(1 for k in deletes if k in target_keys)}
source = last.select('customer_id', 'name', 'city', 'segment', '_change_type').to_arrow()
(deltalake.DeltaTable(TARGET).merge(source, 't.customer_id = s.customer_id', source_alias='s', target_alias='t')
    .when_matched_delete(predicate="s._change_type = 'delete'")
    .when_matched_update(updates={'name': 's.name', 'city': 's.city', 'segment': 's.segment'})
    .when_not_matched_insert(updates={'customer_id': 's.customer_id', 'name': 's.name', 'city': 's.city',
                                      'segment': 's.segment'}, predicate="s._change_type != 'delete'")
    .execute())

json.dump({'last_version': latest}, open('state.json', 'w'))
os.makedirs('out', exist_ok=True)
json.dump(summary, open('out/summary.json', 'w'), indent=2)
snapshot(deltalake.DeltaTable(TARGET), 'out/dim_customer.parquet')
