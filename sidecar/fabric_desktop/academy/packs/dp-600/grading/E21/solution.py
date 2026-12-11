import json
import os

lineage = json.load(open('lineage.json'))
drop = lineage['dropping']
items = lineage['items']

impacted = {i['id'] for i in items
            if any(r['item'] == drop['item'] and drop['column'] in r['columns'] for r in i['reads'])}
grew = True
while grew:
    grew = False
    for i in items:
        if i['id'] not in impacted and any(r['item'] in impacted for r in i['reads']):
            impacted.add(i['id'])
            grew = True

safe = sorted(i['id'] for i in items if i['id'] != drop['item'] and i['id'] not in impacted)
os.makedirs('out', exist_ok=True)
json.dump({'impacted': sorted(impacted), 'safe': safe}, open('out/impact.json', 'w'), indent=2)
