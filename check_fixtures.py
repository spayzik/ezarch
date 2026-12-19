"""Проверка согласованности примеров. Тестов приложения здесь нет."""
from pathlib import Path
import csv, json
from decimal import Decimal
root = Path(__file__).parent / 'fixtures'
def read_csv(name):
    with (root / f'{name}.csv').open(encoding='utf-8-sig', newline='') as file:
        rows = list(csv.DictReader(file))
    by_id = {r['external_id']: r for r in rows}
    assert len(rows) == len(by_id) and '' not in by_id
    return by_id
def read_json(name):
    return json.loads((root / f'{name}.json').read_text(encoding='utf-8'))
systems, flows, fields, mappings = map(read_csv, ['systems','flows','fields','mapping'])
checks, crm, routes = map(read_json, ['checks','crm','routes'])
for f in flows.values():
    assert f['sender'] in systems and f['receiver'] in systems
    if f['reply_to']:
        req = flows[f['reply_to']]
        assert (req['sender'],req['receiver']) == (f['receiver'],f['sender'])
for field in fields.values():
    assert field['flow_id'] in flows and field['master_id'] in systems
for m in mappings.values():
    assert fields[m['source_field']]['type'] == fields[m['target_field']]['type']
steps = [flows['F-A'+str(i)] for i in range(1,5)]
assert all(a['receiver']==b['sender'] for a,b in zip(steps,steps[1:]))
actual = dict(systems=len(systems),interactions=len({f['interaction_id'] for f in flows.values()}),flows=len(flows),fields=len(fields),mappings=len(mappings),route=[steps[0]['sender']]+[s['receiver'] for s in steps])
assert actual == checks['after_publication']
a4 = {x['path'] for x in fields.values() if x['flow_id']=='F-A4'}
obs = {f['name'] for f in routes['routes'][0]['response']['schema']}
assert obs - a4 == {'validUntil'} and a4 <= obs
assert len(a4)==checks['discovery']['published_A4_fields'] and len(obs)==checks['discovery']['observed_A4_fields']
assert len(obs-a4)+len(routes['aliases'])+sum('receiver_alias' in v for v in routes['routes'])==checks['discovery']['pending']
amount = sum(Decimal(row['plan_rub_2026']) for row in systems.values())
assert crm['paid_seats']*crm['annual_unit_price_rub']==int(systems['CRM']['plan_rub_2026'])
unused = crm['paid_seats']-crm['active_unique_90d']
limit = max(0, min(unused-crm['reserved_seats'],crm['paid_seats']-crm['min_seats']))
assert dict(total_plan_rub=amount,inactive_seats=unused,removable_upper_limit=limit,potential_rub=limit*crm['annual_unit_price_rub'],confirmed_rub=crm['confirmed_savings_rub'])==checks['portfolio']
print('OK',actual, checks['portfolio'])
