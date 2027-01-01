import json
import os
import polars as pl

customers = pl.read_csv('customers.csv')
orders = pl.read_ndjson('orders.json')
stores = pl.read_csv('stores.tsv', truncate_ragged_lines=True)
known = set(customers['customer_id'].to_list())
profile = {
    'customers': {'rows': customers.height, 'columns': customers.width,
                  'missing_email': customers['email'].null_count(), 'distinct_ids': customers['customer_id'].n_unique()},
    'orders': {'rows': orders.height, 'columns': orders.width,
               'without_customer': sum(1 for c in orders['customer_id'].to_list() if c is None or c not in known),
               'amount': round(orders['amount'].sum(), 2)},
    'stores': {'rows': stores.height, 'columns': stores.width},
}

os.makedirs('out', exist_ok=True)
json.dump(profile, open('out/profile.json', 'w'), indent=2)
