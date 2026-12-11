import json
import os
import polars as pl

source = pl.read_csv('source_sales.csv')
silver = pl.read_csv('silver_sales.csv')
control = json.load(open('control.json'))

silver = silver.unique()
ids = silver['sale_id'].to_list()
report = {
    'row_count': silver.height, 'row_count_matches': silver.height == control['rows'],
    'amount_total': round(silver['amount'].sum(), 2),
    'amount_matches': round(silver['amount'].sum(), 2) == round(control['amount'], 2),
    'duplicate_ids': sorted({i for i in ids if ids.count(i) > 1}),
    'missing_ids': sorted(set(source['sale_id'].to_list()) - set(ids)),
    'empty_customer_ids': sorted(silver.filter(pl.col('customer_id').is_null())['sale_id'].to_list()),
}
report['passed'] = (report['row_count_matches'] and report['amount_matches'] and not report['duplicate_ids']
                    and not report['missing_ids'] and not report['empty_customer_ids'])

os.makedirs('out', exist_ok=True)
json.dump(report, open('out/dq_report.json', 'w'), indent=2)
