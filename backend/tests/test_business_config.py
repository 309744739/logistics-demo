import copy
import io

from openpyxl import load_workbook
from sqlalchemy import select

from test_system import env, order, split_shipment  # noqa: F401
from app.db import Carrier, Shipment, Setting
from app.integrations import store_waybill
from app.business_config import KEY
from test_carrier_import import upload, sample


def config(c, t):
    return c.get('/api/business-config', headers=t['operator']).json()


def save(c, t, data, expected=200):
    result = c.put('/api/business-config', json=data, headers=t['operator'])
    assert result.status_code == expected, result.text
    return result.json()


def test_config_defaults_create_region_mode_and_carrier_import(env):
    c, t, f = env
    data = config(c, t)
    assert data['revision'] == 0
    assert [v['name'] for v in data['regions']] == ['美国西部', '美国中部', '美国东部', '墨西哥']
    data['regions'].append({'name': '加拿大', 'active': True})
    data['modes'].append({'name': '加拿大经济线', 'active': True})
    updated = save(c, t, data)
    assert updated['revision'] == 1
    body = {'code': 'CA', 'name': '加拿大承运商', 'services': [{'region': '加拿大', 'mode': '加拿大经济线', 'customs': '双清包税'}]}
    assert c.post('/api/carriers', json=body, headers=t['operator']).status_code == 200
    imported = sample('IMPORT-CA', region='加拿大', mode='加拿大经济线')
    assert upload(c, t, [imported]).status_code == 200
    template = c.get('/api/carriers/import-template', headers=t['operator'])
    wb = load_workbook(io.BytesIO(template.content))
    assert '加拿大' in [cell.value for cell in wb['下拉选项']['H']]
    assert '加拿大经济线' in [cell.value for cell in wb['下拉选项']['I']]
    assert c.get('/api/business-config', headers=t['viewer']).status_code == 200
    assert c.put('/api/business-config', json=updated, headers=t['viewer']).status_code == 403
    assert c.put('/api/business-config', json=updated, headers=t['finance']).status_code == 403
    save(c, t, data, 409)


def test_mapping_normalizes_carrier_service_and_excel(env):
    c, t, f = env
    data = config(c, t)
    data['mappings'] = [{'carrier_id': 1, 'source_field': 'service.name', 'source_mode': 'CZ-美国特快', 'internal_mode': '美森快船', 'active': True}]
    save(c, t, data)
    body = {'code': 'CZ', 'name': '创展', 'provider': 'czgj', 'services': [{'region': '美国西部', 'mode': 'CZ-美国特快', 'customs': '双清'}]}
    r = c.put('/api/carriers/1', json=body, headers=t['operator'])
    assert r.status_code == 200, r.text
    carrier = c.get('/api/carriers', headers=t['viewer']).json()[0]
    assert carrier['services'][0]['mode'] == '美森快船'
    assert carrier['services'][0]['carrier_service'] == 'CZ-美国特快'
    assert carrier['services'][0]['name'] == '美国西部 · 美森快船 · 双清'
    row = sample('CZ', mode='CZ-美国特快')
    row[1] = '创展'
    row[2] = 'czgj'
    assert upload(c, t, [row]).status_code == 200
    with f() as db:
        assert {s['mode'] for s in db.get(Carrier, 1).data['services']} == {'美森快船'}


def test_mapping_pending_suggestions_use_exact_configured_fields(env):
    c, t, f = env
    data = config(c, t)
    data['mappings'] = [{'carrier_id': 1, 'source_field': 'service.name', 'source_mode': 'CZ-快船', 'internal_mode': '美森快船', 'active': True}]
    saved = save(c, t, data)
    with f() as db:
        store_waybill(db, 'czgj', 'EXACT', '', '', {'service': {'name': 'CZ-快船'}})
        store_waybill(db, 'czgj', 'WRONG-FIELD', '', '', {'name': 'CZ-快船'})
        store_waybill(db, 'czgj', 'PARTIAL', '', '', {'service': {'name': 'CZ-快船-其他'}})
        store_waybill(db, 'huoxing', 'WRONG-CARRIER', '', '', {'service': {'name': 'CZ-快船'}})
        db.commit()
    rows = {row['waybill']: row for row in c.get('/api/waybill-matches', headers=t['operator']).json()}
    assert rows['EXACT']['service_matches'][0]['internal_mode'] == '美森快船'
    for key in ['WRONG-FIELD', 'PARTIAL', 'WRONG-CARRIER']:
        assert rows[key]['service_matches'] == []
    saved['mappings'][0]['active'] = False
    save(c, t, saved)
    assert all(not row['service_matches'] for row in c.get('/api/waybill-matches', headers=t['operator']).json())


def test_config_references_disabled_options_and_snapshot_safety(env):
    c, t, f = env
    a = order(c, t)
    split_shipment(c, t, [{'order_id': a['id'], 'quantity': 50}], 'CONFIG-SNAPSHOT')
    data = config(c, t)
    # A legacy mode referenced by carrier and historical shipment cannot be removed.
    removed = copy.deepcopy(data)
    removed['modes'] = [v for v in removed['modes'] if v['name'] != '海运']
    save(c, t, removed, 409)
    with f() as db:
        before = copy.deepcopy(db.get(Shipment, 1).data)
    data['regions'].append({'name': '暂用地区', 'active': False})
    saved = save(c, t, data)
    body = {'code': 'DISABLED', 'name': '停用地区测试', 'services': [{'region': '暂用地区', 'mode': '美森快船'}]}
    assert c.post('/api/carriers', json=body, headers=t['operator']).status_code in (400, 422)
    with f() as db:
        assert db.get(Shipment, 1).data == before
        assert db.get(Setting, KEY).data['revision'] == saved['revision']


def test_config_duplicate_and_invalid_mapping_rejected(env):
    c, t, _ = env
    data = config(c, t)
    duplicate = copy.deepcopy(data)
    duplicate['regions'].append(duplicate['regions'][0])
    save(c, t, duplicate, 422)
    data['mappings'] = [{'carrier_id': 999, 'source_field': 'name', 'source_mode': 'A', 'internal_mode': '美森快船'}]
    save(c, t, data, 400)
    data['mappings'][0]['carrier_id'] = 1
    data['mappings'][0]['source_field'] = 'service[0].name'
    save(c, t, data, 422)
    data['mappings'][0]['source_field'] = 'name'
    data['mappings'][0]['internal_mode'] = '未定义'
    save(c, t, data, 400)
    data['mappings'][0]['internal_mode'] = '美森快船'
    data['mappings'].append(copy.deepcopy(data['mappings'][0]))
    save(c, t, data, 422)
