import io
import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from openpyxl import Workbook
from app.db import Base, User, Carrier, Order, Shipment, RawRecord, DailySequence, SyncJob
from app.auth import database, hash_password
from app.main import app, HEADERS
from app.domain import next_number, update_alerts, dt
from app.integrations import upsert_stock, sync_tracks, aware_time
from app.jobs import execute_one


@pytest.fixture
def env(monkeypatch):
    monkeypatch.delenv('CROSSBORDER_DEMO', raising=False)
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as db:
        for role in ['admin', 'operator', 'finance', 'viewer']:
            db.add(User(username=role, name=role, role=role, password_hash=hash_password('TestPassword123!')))
        db.add(Carrier(code='CZ', data={'name': '测试创展', 'provider': 'czgj', 'active': True, 'services': [{'name': '海运 · 双清', 'mode': '海运', 'customs': '双清', 'departure_days': 24, 'transit_days': 240, 'clearance_days': 24, 'delivery_days': 48}]}))
        db.commit()
    def dependency():
        with factory() as db:
            try:
                yield db
                db.commit()
            except Exception:
                db.rollback()
                raise
    app.dependency_overrides[database] = dependency
    monkeypatch.setattr('app.main.SessionLocal', factory)
    monkeypatch.setattr('app.jobs.SessionLocal', factory)
    with TestClient(app) as client:
        tokens = {role: {'Authorization': 'Bearer '+client.post('/api/login', json={'username': role, 'password': 'TestPassword123!'}).json()['token']} for role in ['admin', 'operator', 'finance', 'viewer']}
        yield client, tokens, factory
    app.dependency_overrides.clear()
    engine.dispose()


def payload(**kwargs):
    return {'stock_number': 'BH001', 'sku': 'SKU-A', 'name': '产品A', 'quantity': 100, 'origin': '深圳', 'destination': '美西', **kwargs}


def order(client, tokens, **kwargs):
    r = client.post('/api/orders', json=payload(**kwargs), headers=tokens['admin'])
    assert r.status_code == 200, r.text
    return r.json()


def shipment(client, tokens, allocations, **kwargs):
    r = client.post('/api/shipments', json={'carrier_id': 1, 'service_name': '海运 · 双清', 'planned_handover': '2026-01-01T08:00:00+08:00', 'order_ids': [a['order_id'] for a in allocations], 'waybill': 'TEST-' + __import__('uuid').uuid4().hex, **kwargs}, headers=tokens['admin'])
    return r


def test_single_sku_generation_and_business_uniqueness(env):
    c, t, f = env
    a = order(c, t)
    b = order(c, t, sku='SKU-B')
    assert a['number'].startswith('WL') and a['number'][-4:] == '0001'
    assert b['number'][-4:] == '0002'
    assert c.post('/api/orders', json=payload(), headers=t['admin']).status_code == 409
    assert c.post('/api/orders', json={**payload(sku='C'), 'items': []}, headers=t['admin']).status_code == 422
    with f() as db:
        seq = db.scalar(select(DailySequence))
        seq.value = 9999
        db.commit()
    assert c.post('/api/orders', json=payload(sku='C'), headers=t['admin']).status_code == 409


def test_whole_order_link_cancel_relink_and_status(env):
    c, t, _ = env
    a, b = order(c, t), order(c, t, sku='SKU-B', quantity=60)
    s1 = shipment(c, t, [{'order_id': a['id']}, {'order_id': b['id']}]).json()
    assert s1['quantity'] == 160
    assert shipment(c, t, [{'order_id': a['id']}]).status_code == 409
    view = c.get('/api/orders/1', headers=t['viewer']).json()
    assert view['unallocated'] == 0 and view['allocated'] == 100
    c.post(f"/api/shipments/{s1['id']}/tracks", json={'time': '2026-01-02T10:00:00+08:00', 'text': '签收', 'node': 'warehouse'}, headers=t['operator'])
    assert c.get('/api/orders/1', headers=t['viewer']).json()['state'] == '全部到仓'
    assert c.put('/api/orders/1', json=payload(quantity=101), headers=t['admin']).status_code == 409
    c.post(f"/api/shipments/{s1['id']}/cancel", json={'reason': '改派'}, headers=t['admin'])
    assert c.get('/api/orders/1', headers=t['viewer']).json()['state'] == '待关联运单'
    assert shipment(c, t, [{'order_id': a['id']}], waybill='NEW-WAYBILL').status_code == 200
    assert c.get('/api/orders/1', headers=t['viewer']).json()['waybill'] == 'NEW-WAYBILL'
    assert c.post('/api/shipments',json={'carrier_id':1,'service_name':'海运 · 双清','planned_handover':'2026-01-01T00:00:00+08:00','waybill':'TEST-ONE','allocations':[{'order_id':b['id'],'quantity':1}]},headers=t['admin']).status_code == 200




def test_route_mismatch_and_duplicate_allocations(env):
    c, t, _ = env
    a = order(c, t)
    b = order(c, t, sku='SKU-B', destination='美东')
    assert shipment(c, t, [{'order_id': a['id'], 'quantity': 20}, {'order_id': b['id'], 'quantity': 20}]).status_code == 400
    assert shipment(c, t, [{'order_id': a['id'], 'quantity': 20}, {'order_id': a['id'], 'quantity': 20}]).status_code == 422


def split_shipment(c, t, allocations, waybill):
    return c.post('/api/shipments', json={
        'carrier_id': 1, 'service_name': '海运 · 双清',
        'planned_handover': '2026-01-01T08:00:00+08:00',
        'allocations': allocations, 'waybill': waybill,
    }, headers=t['operator'])


@pytest.mark.parametrize(('states', 'expected'), [
    ([], '待关联运单'),
    (['已取消'], '待关联运单'),
    (['待发出', '待发出'], '待发出'),
    (['待发出', '运输中'], '部分发出'),
    (['运输中', '运输中'], '运输中'),
    (['运输中', '已到港/到站'], '部分到港'),
    (['已到港/到站', '已到港/到站'], '已到港'),
    (['已到港/到站', '清关完成'], '部分清关'),
    (['清关完成', '已到港/到站'], '部分清关'),
    (['清关完成', '清关完成'], '已清关'),
    (['清关完成', '全部到仓'], '部分到仓'),
    (['全部到仓', '全部到仓'], '全部到仓'),
    (['运输中', '已到港/到站', '清关完成'], '部分清关'),
    (['已取消', '已到港/到站'], '已到港'),
])
def test_logistics_summary_uses_latest_stage_and_marks_mixed(states, expected):
    from app.domain import logistics_summary
    assert logistics_summary(states) == expected


def test_order_list_logistics_summary_across_waybills_and_skus(env):
    c, t, f = env
    a = order(c, t)
    b = order(c, t, sku='SKU-B', quantity=50)
    s1 = split_shipment(c, t, [{'order_id': a['id'], 'quantity': 60}], 'PROGRESS-A').json()
    s2 = split_shipment(c, t, [{'order_id': a['id'], 'quantity': 40}, {'order_id': b['id'], 'quantity': 50}], 'PROGRESS-B').json()
    def set_progress(first, second):
        with f() as db:
            for shipment_id, stage in [(s1['id'], first), (s2['id'], second)]:
                s = db.get(Shipment, shipment_id)
                s.data = {**s.data, 'actual': {stage: '2026-01-03T00:00:00+00:00'}}
            db.commit()
        return {row['sku']: row for row in c.get('/api/orders', headers=t['viewer']).json()}
    rows = set_progress('arrival', 'clearance')
    assert rows['SKU-A']['logistics_state'] == '部分清关'
    assert rows['SKU-B']['logistics_state'] == '已清关'
    assert {r['stock_logistics_state'] for r in rows.values()} == {'部分清关'}
    rows = set_progress('arrival', 'arrival')
    assert {r['logistics_state'] for r in rows.values()} == {'已到港'}
    assert {r['stock_logistics_state'] for r in rows.values()} == {'已到港'}
    rows = set_progress('warehouse', 'clearance')
    assert rows['SKU-A']['logistics_state'] == '部分到仓'
    assert rows['SKU-A']['delivered'] == 60
    rows = set_progress('warehouse', 'warehouse')
    assert {r['stock_logistics_state'] for r in rows.values()} == {'全部到仓'}
    assert rows['SKU-A']['delivered'] == 100
    # Ignore cancelled waybills, while retaining the quantity shortfall.
    assert c.post(f"/api/shipments/{s1['id']}/cancel", json={'reason': '取消第一票'}, headers=t['admin']).status_code == 200
    rows = set_progress('warehouse', 'arrival')
    assert rows['SKU-A']['logistics_state'] == '已到港'
    assert {r['stock_logistics_state'] for r in rows.values()} == {'已到港'}


def test_erp_100_split_60_40_and_delivered_progress(env):
    c, t, f = env
    with f() as db:
        stock = {'stock_number': 'ERP-SPLIT', 'items': [payload(stock_number='ERP-SPLIT')]}
        upsert_stock(db, stock, 'test')
        db.commit()
    initial = c.get('/api/orders/1', headers=t['viewer']).json()
    assert (initial['quantity'], initial['allocated'], initial['unallocated']) == (100, 0, 100)
    s1 = split_shipment(c, t, [{'order_id': 1, 'quantity': 60}], 'WB-60')
    assert s1.status_code == 200, s1.text
    partial = c.get('/api/orders/1', headers=t['viewer']).json()
    assert (partial['quantity'], partial['allocated'], partial['unallocated'], partial['allocation_state']) == (100, 60, 40, '部分关联')
    assert split_shipment(c, t, [{'order_id': 1, 'quantity': 41}], 'TOO-MANY').status_code == 409
    assert len(c.get('/api/shipments', headers=t['viewer']).json()) == 1
    s2 = split_shipment(c, t, [{'order_id': 1, 'quantity': 40}], 'WB-40')
    assert s2.status_code == 200, s2.text
    assert c.post('/api/shipments/1/tracks', json={'time': '2026-01-02T10:00:00+08:00', 'text': '签收', 'node': 'warehouse'}, headers=t['operator']).status_code == 200
    full = c.get('/api/orders/1', headers=t['viewer']).json()
    assert (full['quantity'], full['allocated'], full['unallocated'], full['delivered']) == (100, 100, 0, 60)
    assert full['allocation_state'] == '全部关联' and full['state'] == '部分到仓'
    assert [a['order_quantity'] for a in full['shipments']] == [60, 40]
    assert c.get('/api/orders?q=WB-40', headers=t['viewer']).json()[0]['stock_number'] == 'ERP-SPLIT'
    with f() as db:
        assert upsert_stock(db, stock, 'test')['status'] == 'synced'
        db.commit()
    assert c.get('/api/orders/1', headers=t['viewer']).json()['quantity'] == 100
    assert c.post('/api/shipments/2/cancel', json={'reason': '改派'}, headers=t['admin']).status_code == 200
    cancelled = c.get('/api/orders/1', headers=t['viewer']).json()
    assert cancelled['allocated'] == 60 and cancelled['unallocated'] == 40
    assert len(cancelled['shipments']) == 2 and cancelled['shipments'][1]['state'] == '已取消'
    assert split_shipment(c, t, [{'order_id': 1, 'quantity': 40}], 'WB-RELINK').status_code == 200


def test_merge_skus_and_append_existing_waybill_with_traceability(env):
    c, t, _ = env
    a = order(c, t)
    b = order(c, t, sku='SKU-B', quantity=50)
    s = split_shipment(c, t, [{'order_id': a['id'], 'quantity': 60}], 'MERGED').json()
    body = {'allocations': [{'order_id': b['id'], 'quantity': 50}]}
    r = c.post(f"/api/shipments/{s['id']}/allocations", json=body, headers=t['operator'])
    assert r.status_code == 200, r.text
    assert r.json()['quantity'] == 110
    assert {(a['stock_number'], a['sku'], a['quantity']) for a in r.json()['allocations']} == {('BH001', 'SKU-A', 60), ('BH001', 'SKU-B', 50)}
    assert c.post(f"/api/shipments/{s['id']}/allocations", json=body, headers=t['operator']).status_code == 409
    assert c.post(f"/api/shipments/{s['id']}/allocations", json=body, headers=t['finance']).status_code == 403
    other = order(c, t, stock_number='BH002', sku='SKU-C', quantity=20)
    assert c.post(f"/api/shipments/{s['id']}/allocations", json={'allocations': [{'order_id': other['id'], 'quantity': 20}]}, headers=t['operator']).status_code == 200
    assert {o['stock_number'] for o in c.get('/api/orders?q=MERGED', headers=t['viewer']).json()} == {'BH001', 'BH002'}


def test_order_detail_includes_each_waybill_tracks_without_removed_panels(env):
    c, t, f = env
    a = order(c, t)
    b = order(c, t, stock_number='OTHER-STOCK', sku='OTHER-SKU')
    first = split_shipment(c, t, [{'order_id': a['id'], 'quantity': 60}], 'DETAIL-60').json()
    second = split_shipment(c, t, [{'order_id': a['id'], 'quantity': 40}], 'DETAIL-40').json()
    unrelated = split_shipment(c, t, [{'order_id': b['id'], 'quantity': 100}], 'OTHER').json()
    for shipment_id, time, text in [
        (first['id'], '2026-01-03T00:00:00+08:00', '第一票到港'),
        (first['id'], '2026-01-02T00:00:00+08:00', '第一票发出'),
        (second['id'], '2026-01-04T00:00:00+08:00', '第二票已收货'),
        (unrelated['id'], '2026-01-05T00:00:00+08:00', '不属于本单的轨迹'),
    ]:
        assert c.post(f'/api/shipments/{shipment_id}/tracks', json={'time': time, 'text': text}, headers=t['operator']).status_code == 200
    assert c.post(f"/api/shipments/{second['id']}/cancel", json={'reason': '改派'}, headers=t['admin']).status_code == 200
    view = c.get(f"/api/orders/{a['id']}", headers=t['viewer']).json()
    assert all(key not in view for key in ('history', 'upstream', 'overrides'))
    assert [s['order_quantity'] for s in view['shipments']] == [60, 40]
    assert [track['text'] for track in view['shipments'][0]['tracks']] == ['第一票到港', '第一票发出']
    assert [track['text'] for track in view['shipments'][1]['tracks']] == ['第二票已收货']
    assert view['shipments'][1]['state'] == '已取消'
    with f() as db:
        from app.db import Audit
        assert db.scalar(select(Audit).where(Audit.entity == f"order:{a['id']}")) is not None


@pytest.mark.parametrize('quantity', [0, -1, 1.5, True, '60', None])
def test_invalid_split_quantities_are_rejected(env, quantity):
    c, t, _ = env
    a = order(c, t)
    assert split_shipment(c, t, [{'order_id': a['id'], 'quantity': quantity}], 'INVALID').status_code == 422


def test_match_quantities_idempotent_sync_and_multi_sku_same_waybill(env):
    from app.integrations import store_waybill
    from app.db import WaybillMatch
    c, t, f = env
    a = order(c, t)
    b = order(c, t, sku='SKU-B', quantity=50)
    with f() as db:
        store_waybill(db, 'czgj', 'MATCH-60', 'BH001', 'SKU-A', {}, quantity=60)
        store_waybill(db, 'czgj', 'MATCH-60', 'BH001', 'SKU-A', {}, quantity=60)
        store_waybill(db, 'czgj', 'MATCH-60', 'BH001', 'SKU-B', {})
        db.commit()
        assert len(db.scalars(select(WaybillMatch)).all()) == 2
    rows = c.get('/api/waybill-matches', headers=t['operator']).json()
    known = next(m for m in rows if m['sku'] == 'SKU-A')
    unknown = next(m for m in rows if m['sku'] == 'SKU-B')
    assert known['quantity'] == 60 and unknown['quantity'] is None
    legacy_body = {'carrier_id': 1, 'waybill': 'MATCH-60', 'service_name': '海运 · 双清', 'planned_handover': '2026-01-01T00:00:00+08:00', 'reason': '核对数量', 'order_ids': [a['id']]}
    assert c.post(f"/api/waybill-matches/{known['id']}/confirm", json=legacy_body, headers=t['operator']).status_code == 400
    body = {'carrier_id': 1, 'waybill': 'MATCH-60', 'service_name': '海运 · 双清', 'planned_handover': '2026-01-01T00:00:00+08:00', 'reason': '核对数量', 'allocations': [{'order_id': a['id'], 'quantity': 100}]}
    assert c.post(f"/api/waybill-matches/{known['id']}/confirm", json=body, headers=t['operator']).status_code == 400
    body['allocations'][0]['quantity'] = 60
    r = c.post(f"/api/waybill-matches/{known['id']}/confirm", json=body, headers=t['operator'])
    assert r.status_code == 200, r.text
    assert c.post(f"/api/waybill-matches/{known['id']}/confirm", json=body, headers=t['operator']).status_code == 409
    body['allocations'] = [{'order_id': b['id'], 'quantity': 50}]
    r2 = c.post(f"/api/waybill-matches/{unknown['id']}/confirm", json=body, headers=t['operator'])
    assert r2.status_code == 200, r2.text
    assert r2.json()['shipment_id'] == r.json()['shipment_id']
    with f() as db:
        store_waybill(db, 'czgj', 'MATCH-60', 'BH001', 'SKU-A', {}, quantity=60)
        db.commit()
    assert len(c.get('/api/shipments', headers=t['viewer']).json()) == 1
    assert c.get('/api/orders/1', headers=t['viewer']).json()['allocated'] == 60


def test_alert_current_node_boundaries_and_missing(env):
    c, t, f = env
    a = order(c, t)
    shipment(c, t, [{'order_id': a['id'], 'quantity': 100}])
    instant = datetime(2026, 1, 2, tzinfo=timezone.utc)
    with f() as db:
        s = db.get(Shipment, 1)
        s.data = {**s.data, 'estimated': {'departure': instant.isoformat(), 'arrival': (instant-timedelta(hours=2)).isoformat()}}
        alerts, missing = update_alerts(db, instant)
        assert not alerts
        alerts, _ = update_alerts(db, instant+timedelta(microseconds=1))
        assert alerts[0]['state'] == 'overdue'
        s.data = {**s.data, 'actual': {'arrival': instant.isoformat()}}
        alerts, missing = update_alerts(db, instant)
        assert not alerts and missing[0]['node'] == 'clearance'
        s.data = {**s.data, 'actual': {'warehouse': instant.isoformat()}}
        assert update_alerts(db, instant) == ([], [])


def test_suborders_deduplication_rules_and_reprocess_protection(env):
    c, t, _ = env
    a = order(c, t)
    shipment(c, t, [{'order_id': a['id'], 'quantity': 100}], sub_numbers=['SUB1', 'SUB2'])
    rule = {'name': '签收', 'node': 'warehouse', 'pattern': '签收|delivered', 'exclude': '预计|未签收', 'priority': 100, 'regex': False, 'active': True}
    assert c.post('/api/node-rules', json=rule, headers=t['operator']).status_code == 200
    assert not c.post('/api/node-rules/test', json={'rule': rule, 'text': '预计签收'}, headers=t['operator']).json()['matched']
    assert c.post('/api/node-rules', json={**rule, 'regex': True, 'pattern': '(a+)+'}, headers=t['operator']).status_code == 400
    track = {'time': '2026-01-02T10:00:00+08:00', 'text': '已签收', 'sub_number': 'SUB1'}
    r = c.post('/api/shipments/1/tracks', json=track, headers=t['operator'])
    c.post('/api/shipments/1/tracks', json=track, headers=t['operator'])
    assert len(c.get('/api/shipments/1/tracks', headers=t['viewer']).json()) == 1
    assert c.get('/api/shipments/1', headers=t['viewer']).json()['state'] != '全部到仓'
    c.post('/api/shipments/1/tracks', json={**track, 'time': '2026-01-03T10:00:00+08:00', 'sub_number': 'SUB2'}, headers=t['operator'])
    assert c.get('/api/shipments/1', headers=t['viewer']).json()['actual']['warehouse'] == '2026-01-03T02:00:00+00:00'
    c.patch('/api/tracks/'+str(r.json()['id']), json={'node': 'warehouse', 'reason': '人工核对'}, headers=t['operator'])
    c.put('/api/node-rules/1', json={**rule, 'node': 'arrival'}, headers=t['operator'])
    preview = c.post('/api/shipments/1/reprocess', json={'apply': False}, headers=t['operator']).json()
    assert len(preview['diffs']) == 1
    assert c.post('/api/shipments/1/reprocess', json={'apply': True}, headers=t['operator']).status_code == 409


def test_erp_merge_idempotency_pending_conflicts(env):
    _, _, f = env
    with f() as db:
        stock = {'stock_number': 'ERP001', 'items': [payload(stock_number='ERP001', quantity=30), payload(stock_number='ERP001', quantity=70), payload(stock_number='ERP001', sku='SKU-B', quantity=20)]}
        assert upsert_stock(db, stock, 'test')['status'] == 'synced'
        assert upsert_stock(db, stock, 'test')['status'] == 'synced'
        rows = db.scalars(select(Order)).all()
        assert len(rows) == 2 and rows[0].quantity == 100
        stock['items'][0]['quantity'] = 40
        rows[0].data = {**rows[0].data, 'overrides': {'quantity': 100}}
        assert upsert_stock(db, stock, 'test')['status'] == 'pending'
        assert rows[0].quantity == 100
        assert upsert_stock(db, {'stock_number': 'BAD', 'items': [{'sku': 'X', 'quantity': 1}]}, 'test')['status'] == 'pending'
        assert len(db.scalars(select(Order)).all()) == 2
        assert upsert_stock(db, {'stock_number': 'ERP001', 'cancelled': True}, 'test')['status'] == 'pending'


def test_permissions_no_finance_leak_and_disabled_sessions(env):
    c, t, _ = env
    order(c, t)
    assert c.get('/api/expenses', headers=t['operator']).status_code == 403
    assert c.get('/api/expenses', headers=t['finance']).status_code == 200
    assert c.post('/api/orders', json=payload(sku='B'), headers=t['viewer']).status_code == 403
    assert c.get('/api/audit-logs', headers=t['finance']).status_code == 403
    assert 'costs' not in c.get('/api/orders/1', headers=t['operator']).json()
    assert c.patch('/api/users/4', json={'active': False}, headers=t['admin']).status_code == 200
    assert c.get('/api/orders', headers=t['viewer']).status_code == 401
    assert c.get('/api/auth/feishu/callback?code=x&state=unknown').status_code == 401


def test_excel_atomic_import_and_export(env):
    c, t, _ = env
    wb = Workbook()
    ws = wb.active
    ws.append(list(HEADERS.values()))
    a = payload()
    bad = payload(sku='B', quantity=-1)
    for row in [a, bad]:
        ws.append([row.get(k) for k in HEADERS])
    buffer = io.BytesIO()
    wb.save(buffer)
    r = c.post('/api/orders/import', files={'file': ('test.xlsx', buffer.getvalue())}, headers=t['operator'])
    assert r.status_code == 422 and r.json()['errors'][0]['line'] == 3
    assert c.get('/api/orders', headers=t['viewer']).json() == []
    order(c, t, name='=HYPERLINK("evil")')
    from openpyxl import load_workbook
    exported = load_workbook(io.BytesIO(c.get('/api/orders/export', headers=t['viewer']).content))
    assert exported.active.cell(2, 3).value.startswith("'")


def test_provider_contract_t6_and_timezone(env):
    c, t, f = env
    a = order(c, t)
    shipment(c, t, [{'order_id': a['id'], 'quantity': 100}], waybill='CZ001')
    payload_response = {'data': [{'waybillnumber': 'CZ001', 'orderstatusName': '已签收', 'trackItems': [{'trackdate_utc8': '2026-01-01 10:00:00', 'info': '预计派送'}]}]}
    with f() as db, patch('app.integrations.czgj', return_value=payload_response) as mock:
        assert sync_tracks(db, db.get(Shipment, 1), 'test') == 1
        assert mock.call_args.args[1] == {'waybillnumber': ['CZ001']}
        assert db.get(Shipment, 1).data['actual'] == {}
    with pytest.raises(HTTPException):
        aware_time('2026-01-01 10:00:00')
    assert aware_time(0) == '1970-01-01T00:00:00+00:00'


from fastapi import HTTPException


def test_persistent_job_failure_and_dedup(env):
    c, t, f = env
    body = {'provider': 'lingxing', 'kind': 'orders', 'shipment_ids': []}
    a = c.post('/api/sync-jobs', json=body, headers=t['operator']).json()
    b = c.post('/api/sync-jobs', json=body, headers=t['operator']).json()
    assert a['id'] == b['id']
    with patch('app.jobs.sync_lingxing', side_effect=HTTPException(400, '缺少领星授权')):
        assert execute_one()
    with f() as db:
        job = db.get(SyncJob, a['id'])
        assert job.status == 'failed' and job.active_key is None and job.data['error'] == '缺少领星授权'


def test_dashboard_filters_and_unique_orders(env):
    c, t, _ = env
    a = order(c, t, platform='Amazon', weight=100)
    order(c, t, sku='B', platform='TikTok', weight=50)
    shipment(c, t, [{'order_id': a['id']}])
    assert shipment(c, t, [{'order_id': a['id']}]).status_code == 409
    d = c.get('/api/dashboard?platform=Amazon', headers=t['viewer']).json()
    assert d['total'] == 1 and d['weight'] == 100 and d['overdue'] == 1
    assert len(d['alerts']) == 1
    assert c.get('/api/dashboard?start=2026-12-01&end=2026-01-01', headers=t['viewer']).status_code == 400




def test_sequence_concurrency(tmp_path):
    engine = create_engine('sqlite:///'+str(tmp_path/'sequence.db'), connect_args={'timeout': 20})
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine)
    def allocate(_):
        with factory() as db:
            value = next_number(db)
            db.commit()
            return value
    with ThreadPoolExecutor(max_workers=6) as pool:
        values = list(pool.map(allocate, range(24)))
    assert len(set(values)) == 24
    engine.dispose()


def test_feishu_binding_single_use_exchange_and_callback(env, monkeypatch):
    c, t, f = env
    monkeypatch.setenv('FEISHU_APP_ID', 'test-app')
    monkeypatch.setenv('FEISHU_APP_SECRET', 'test-secret')
    monkeypatch.setenv('FEISHU_REDIRECT_URI', 'http://testserver/api/auth/feishu/callback')
    with f() as db:
        db.get(User, 1).feishu_id = 'ou_bound'
        db.commit()
    from urllib.parse import urlparse, parse_qs
    r = c.get('/api/auth/feishu/start', follow_redirects=False)
    state = parse_qs(urlparse(r.headers['location']).query)['state'][0]
    class Response:
        def raise_for_status(self):
            pass
        def json(self):
            return {'code': 0, 'data': {'open_id': 'ou_bound'}}
    with patch('app.main.provider_request', return_value={'code': 0, 'access_token': 'private-token'}), patch('httpx.get', return_value=Response()):
        result = c.get('/api/auth/feishu/callback', params={'code': 'authorization-code', 'state': state}, follow_redirects=False)
        assert result.status_code == 307
        assert 'private-token' not in result.headers['location']
        code = result.headers['location'].split('exchange=')[1]
        exchange = c.post('/api/auth/feishu/exchange', json={'code': code})
        assert exchange.status_code == 200
        assert c.post('/api/auth/feishu/exchange', json={'code': code}).status_code == 401
        assert c.get('/api/auth/feishu/callback', params={'code': 'again', 'state': state}).status_code == 401


def test_huoxing_protocol_and_failed_job_keeps_success_time(env):
    c, t, f = env
    a = order(c, t)
    shipment(c, t, [{'order_id': a['id'], 'quantity': 100}], waybill='HX001')
    with f() as db:
        carrier = db.get(Carrier, 1)
        carrier.data = {**carrier.data, 'provider': 'huoxing'}
        s = db.get(Shipment, 1)
        s.data = {**s.data, 'last_sync': '2026-01-01T00:00:00+00:00'}
        db.commit()
    response = {'data': {'shipment': {'shipment_id': 'HX001', 'status': 'in_transit', 'traces': [{'time': 1767225600, 'info': '发出原文'}]}}}
    with f() as db, patch('app.integrations.huoxing', return_value=response) as mock:
        assert sync_tracks(db, db.get(Shipment, 1), 'test') == 1
        assert mock.call_args.args == ('get_tracking', {'shipment_id': 'HX001', 'language': 'zh'})
        assert db.get(Shipment, 1).data['raw_status'] == 'in_transit'
    job = c.post('/api/sync-jobs', json={'provider': 'huoxing', 'kind': 'tracks', 'shipment_ids': [1]}, headers=t['operator']).json()
    with patch('app.jobs.sync_tracks', side_effect=HTTPException(400, '网络超时')):
        execute_one()
    with f() as db:
        assert db.get(Shipment, 1).data['last_sync'] == '2026-01-01T00:00:00+00:00'
        assert db.get(Shipment, 1).data['sync_error'] == '网络超时'
        assert db.get(SyncJob, job['id']).status == 'failed'


def test_acknowledge_erp_issue_and_reopen_on_new_source(env):
    c, t, f = env
    stock = {'stock_number': 'REMOVED', 'cancelled': True}
    c.post('/api/raw-records/import', json={'stock': stock}, headers=t['operator'])
    rows = c.get('/api/raw-records', headers=t['operator']).json()
    ident = rows[0]['id']
    assert c.post(f'/api/raw-records/{ident}/acknowledge', json={'reason': '人工确认保留历史运输'}, headers=t['operator']).status_code == 200
    with f() as db:
        assert upsert_stock(db, stock, 'test')['status'] == 'acknowledged'
        assert upsert_stock(db, {**stock, 'status': 99}, 'test')['status'] == 'pending'


def test_fill_missing_waybill_and_distinct_target_jobs(env):
    c, t, factory = env
    a = order(c, t)
    shipment(c, t, [{'order_id': a['id'], 'quantity': 40}])
    b = order(c, t, sku='SECOND')
    shipment(c, t, [{'order_id': b['id']}])
    with factory() as db:
        db.get(Shipment, 1).waybill = None
        db.commit()
    assert c.patch('/api/shipments/1', json={'waybill': 'NEW-WAYBILL', 'sub_numbers': ['SUB-A'], 'reason': '补齐运单号'}, headers=t['operator']).status_code == 200
    assert c.get('/api/shipments/1', headers=t['viewer']).json()['waybill'] == 'NEW-WAYBILL'
    j1 = c.post('/api/sync-jobs', json={'provider': 'czgj', 'kind': 'tracks', 'shipment_ids': [1]}, headers=t['operator']).json()
    j2 = c.post('/api/sync-jobs', json={'provider': 'czgj', 'kind': 'tracks', 'shipment_ids': [2]}, headers=t['operator']).json()
    assert j1['id'] != j2['id']


def test_concurrent_quantity_allocation_cannot_exceed_order(tmp_path):
    from app.schemas import OrderIn, ShipmentIn
    from app.domain import save_order, create_shipment
    engine = create_engine('sqlite:///'+str(tmp_path/'allocation.db'), connect_args={'timeout': 20})
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as db:
        db.add(Carrier(code='C', data={'name': 'C', 'provider': 'manual', 'active': True, 'services': [{'name': '海运 · 双清', 'mode': '海运', 'customs': '双清', 'departure_days': 1, 'transit_days': 1, 'clearance_days': 1, 'delivery_days': 1}]}))
        save_order(db, OrderIn(**payload()), 'test')
        db.commit()
    def allocate(_):
        with factory() as db:
            try:
                create_shipment(db, ShipmentIn(carrier_id=1, service_name='海运 · 双清', planned_handover='2026-01-01T00:00:00+08:00', allocations=[{'order_id': 1, 'quantity': 60}]), 'test')
                db.commit()
                return True
            except HTTPException:
                db.rollback()
                return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(allocate, range(2))) == [False, True]
    engine.dispose()


def test_carrier_time_configuration_without_warehouses(env):
    c,t,_=env
    data={'code':'NEW','name':'新运输方','services':[{'mode':'海运','customs':'双清包税','departure_days':24,'transit_days':360,'clearance_days':48,'delivery_days':72}]}
    r=c.post('/api/carriers',json=data,headers=t['operator'])
    assert r.status_code==200
    carriers=c.get('/api/carriers',headers=t['viewer']).json()
    service=next(v for v in carriers if v['code']=='NEW')['services'][0]
    assert 'origin' not in service and 'destination' not in service
    assert service['name']=='海运 · 双清包税'
    assert c.post('/api/carriers',json={**data,'code':'DUP','services':data['services']*2},headers=t['operator']).status_code==422
    assert c.post('/api/carriers',json={**data,'code':'DUP-MODE','services':[data['services'][0],{**data['services'][0],'mode':'空运'}]},headers=t['operator']).status_code==200
    a=order(c,t,origin='广州',destination='欧洲')
    r=c.post('/api/shipments',json={'carrier_id':r.json()['id'],'service_name':service['name'],'waybill':'TEST-REGION','order_ids':[a['id']],'planned_handover':'2026-01-01T00:00:00+08:00'},headers=t['operator'])
    assert r.status_code==200


def test_legacy_partial_records_are_preserved_as_partial_allocations(env):
    c,t,f=env
    a=order(c,t)
    shipment(c,t,[{'order_id':a['id']}])
    from app.db import Allocation
    with f() as db:
        link=db.scalar(select(Allocation))
        link.quantity=40
        db.commit()
    view=c.get('/api/orders/1',headers=t['viewer']).json()
    assert view['state']=='部分关联' and not view['legacy_conflict']
    assert view['allocated'] == 40 and view['unallocated'] == 60
    assert shipment(c,t,[{'order_id':a['id']}]).status_code==409


def test_carrier_upgrade_preserves_snapshots_and_conflicting_history(env):
    from app.db import Setting, Audit
    from app.upgrade import upgrade_carriers
    c,t,f=env
    a=order(c,t)
    shipment(c,t,[{'order_id':a['id']}])
    with f() as db:
        snapshot=dict(db.get(Shipment,1).data['service'])
        carrier=db.get(Carrier,1)
        old={**carrier.data['services'][0],'origin':'深圳','destination':'美西'}
        carrier.data={**carrier.data,'services':[old,{**old,'destination':'欧洲','transit_days':999}]}
        marker=db.get(Setting,'upgrade:carrier-customs-v1.1')
        if marker:
            db.delete(marker)
            db.flush()
        upgrade_carriers(db)
        assert len(carrier.data['services'])==1
        assert 'origin' not in carrier.data['services'][0]
        assert carrier.data['service_upgrade_review'][0]['transit_days']==999
        assert db.get(Shipment,1).data['service']==snapshot
        db.flush()
        count=len(db.scalars(select(Audit)).all())
        upgrade_carriers(db)
        db.flush()
        assert len(db.scalars(select(Audit)).all())==count


def test_overdue_grace_days_strict_boundary_config_and_resolution(env):
    from app.db import Setting, Alert
    c,t,f=env
    a=order(c,t)
    shipment(c,t,[{'order_id':a['id']}])
    assert c.put('/api/settings',json={'overdue_days':1.5},headers=t['admin']).status_code==200
    assert c.put('/api/settings',json={'overdue_days':-1},headers=t['admin']).status_code==422
    assert c.put('/api/settings',json={'overdue_days':1},headers=t['operator']).status_code==403
    assert c.put('/api/settings',json={'lead_hours':24},headers=t['admin']).status_code==422
    e=datetime(2026,1,1,tzinfo=timezone.utc)
    with f() as db:
        sh=db.get(Shipment,1)
        sh.data={**sh.data,'estimated':{'departure':e.isoformat()}}
        for instant in [e-timedelta(days=1),e,e+timedelta(days=1.5)]:
            assert not update_alerts(db,instant)[0]
        a=update_alerts(db,e+timedelta(days=1.5,microseconds=1))[0]
        assert len(a)==1 and a[0]['state']=='overdue'
        assert a[0]['deadline']==(e+timedelta(days=1.5)).isoformat()
        assert 'hours' not in a[0]
        db.get(Setting,'alerts').data={'overdue_days':3}
        assert not update_alerts(db,e+timedelta(days=2))[0]
        old=db.scalar(select(Alert).where(Alert.shipment_id==1,Alert.node=='departure'))
        assert old.data['state']=='resolved'
        sh.data={**sh.data,'actual':{'warehouse':e.isoformat()}}
        assert update_alerts(db,e+timedelta(days=100))==([],[])


def test_hours_to_days_upgrade_preserves_estimates_and_is_idempotent(env):
    from app.db import Setting, Alert
    from app.upgrade import upgrade_days
    from app.domain import recompute_estimates
    c,t,f=env
    a=order(c,t)
    shipment(c,t,[{'order_id':a['id']}])
    with f() as db:
        marker=db.get(Setting,'upgrade:days-overdue-v1.3')
        if marker:
            db.delete(marker)
        db.flush()
        legacy={'name':'海运 · 双清','mode':'海运','customs':'双清','departure_hours':12,'transit_hours':360,'clearance_hours':48,'delivery_hours':72}
        carrier=db.get(Carrier,1)
        carrier.data={**carrier.data,'services':[legacy]}
        sh=db.get(Shipment,1)
        prior=dict(sh.data['estimated'])
        sh.data={**sh.data,'service':legacy}
        setting=db.get(Setting,'alerts')
        if not setting:
            setting=Setting(key='alerts',data={'lead_hours':24})
            db.add(setting)
        else:
            setting.data={'lead_hours':24}
        db.flush()
        upgrade_days(db)
        assert carrier.data['services'][0]['departure_days']==0.5
        assert carrier.data['services'][0]['transit_days']==15
        assert 'departure_hours' not in carrier.data['services'][0]
        assert sh.data['estimated']==prior
        assert setting.data=={'overdue_days':1}
        upgrade_days(db)
        assert carrier.data['services'][0]['departure_days']==0.5
        calculated=recompute_estimates({**sh.data,'actual':{},'locks':{},'estimated':{}})
        assert dt(calculated['estimated']['departure'])-dt(sh.data['planned_handover'])==timedelta(days=0.5)


def test_carrier_region_and_logistics_service_combinations(env):
    c, t, _ = env
    base = {'region': '美国西部', 'mode': '美森快船', 'customs': '双清包税'}
    services = [base, {**base, 'region': '美国东部'}, {**base, 'mode': '空运快线'}]
    body = {'code': 'REGIONAL', 'name': '分区承运商', 'services': services}
    response = c.post('/api/carriers', json=body, headers=t['operator'])
    assert response.status_code == 200, response.text
    saved = next(row for row in c.get('/api/carriers', headers=t['viewer']).json() if row['code'] == 'REGIONAL')
    assert [s['name'] for s in saved['services']] == ['美国西部 · 美森快船 · 双清包税', '美国东部 · 美森快船 · 双清包税', '美国西部 · 空运快线 · 双清包税']
    assert c.post('/api/carriers', json={**body, 'code': 'DUP-REGION', 'services': [base, base]}, headers=t['operator']).status_code == 422
    assert c.post('/api/carriers', json={**body, 'code': 'BAD-REGION', 'services': [{**base, 'region': '未知地区'}]}, headers=t['operator']).status_code == 422
    assert c.post('/api/carriers', json={**body, 'code': 'BAD-MODE', 'services': [{**base, 'mode': '未知物流'}]}, headers=t['operator']).status_code == 422
    for region in ['美国西部', '美国中部', '美国东部', '墨西哥']:
        for mode in ['美森快船', '美森加班', '普船', '以星快船', '空运经济', '空运快线', '经济普船', '限时达', '空运']:
            from app.schemas import ServiceIn
            assert ServiceIn(region=region, mode=mode).region == region


def test_list_exception_next_node_boundary_clearance_and_completion(env):
    from app.domain import shipment_exception
    c, t, f = env
    a = order(c, t)
    s1 = split_shipment(c, t, [{'order_id': a['id'], 'quantity': 60}], 'EXCEPTION-A').json()
    s2 = split_shipment(c, t, [{'order_id': a['id'], 'quantity': 40}], 'EXCEPTION-B').json()
    instant = datetime(2026, 1, 3, tzinfo=timezone.utc)
    with f() as db:
        s = db.get(Shipment, s1['id'])
        s.data = {**s.data, 'actual': {}, 'estimated': {'departure': '2020-01-01T00:00:00+00:00'}}
        assert shipment_exception(s, instant) == {'exception_state': '正常', 'next_node': None, 'next_estimated': None}
        s.data = {**s.data, 'actual': {'received': '2020-01-01T00:00:00+00:00'}}
        assert shipment_exception(s, instant)['exception_state'] == '超时'
        assert shipment_exception(s, instant)['next_node'] == 'departure'
        s.data = {**s.data, 'actual': {'arrival': '2026-01-02T00:00:00+00:00'}, 'estimated': {'clearance': instant.isoformat(), 'warehouse': '2099-01-01T00:00:00+00:00'}}
        assert shipment_exception(s, instant)['exception_state'] == '正常'
        assert shipment_exception(s, instant+timedelta(microseconds=1)) == {'exception_state': '超时', 'next_node': 'clearance', 'next_estimated': instant.isoformat()}
        s.data = {**s.data, 'actual': {'clearance': instant.isoformat()}}
        assert shipment_exception(s, instant)['next_node'] == 'warehouse'
        assert shipment_exception(s, instant)['exception_state'] == '正常'
        s.data = {**s.data, 'estimated': {}}
        assert shipment_exception(s, instant)['exception_state'] == '待补充时效'
        s.data = {**s.data, 'actual': {'warehouse': instant.isoformat()}}
        assert shipment_exception(s, instant)['exception_state'] == '正常'
        s.data = {**s.data, 'actual': {'arrival': '2026-01-02T00:00:00+00:00'}, 'estimated': {'clearance': instant.isoformat()}, 'cancelled': True}
        assert shipment_exception(s, instant+timedelta(days=1))['exception_state'] == '正常'
        s.data = {**s.data, 'cancelled': False}
        future = db.get(Shipment, s2['id'])
        future.data = {**future.data, 'estimated': {'departure': '2099-01-01T00:00:00+00:00'}}
        db.commit()
    assert c.get('/api/orders', headers=t['viewer']).json()[0]['exception_state'] == '超时'
    shipments = c.get('/api/shipments', headers=t['viewer']).json()
    assert next(row for row in shipments if row['id'] == s1['id'])['exception_state'] == '超时'
    assert next(row for row in shipments if row['id'] == s2['id'])['exception_state'] == '正常'
    assert all(row['stock_numbers'] == ['BH001'] for row in shipments)


def test_public_shipments_require_waybill_and_preserve_legacy(env):
    c,t,f=env
    a=order(c,t)
    body={'carrier_id':1,'service_name':'海运 · 双清','planned_handover':'2026-01-01T00:00:00+08:00','allocations':[{'order_id':a['id'],'quantity':60}]}
    for number in [None,'','   ']:
        assert c.post('/api/shipments',json={**body,'waybill':number},headers=t['operator']).status_code==422
    assert c.get('/api/shipments',headers=t['viewer']).json()==[]
    valid=c.post('/api/shipments',json={**body,'waybill':'REQUIRED-WB'},headers=t['operator'])
    assert valid.status_code==200
    ident=valid.json()['id']
    assert c.patch(f'/api/shipments/{ident}',json={'waybill':'','reason':'测试'},headers=t['operator']).status_code==422
    with f() as db:
        db.get(Shipment,ident).waybill=None
        db.commit()
    assert c.get(f'/api/shipments/{ident}',headers=t['viewer']).json()['quantity']==60
    assert c.post(f'/api/shipments/{ident}/allocations',json={'allocations':[{'order_id':a['id'],'quantity':1}]},headers=t['operator']).status_code==409


def test_clearance_alert_boundary_and_resolution(env):
    from app.db import Alert, Setting
    c, t, factory = env
    a = order(c, t)
    shipment(c, t, [{'order_id': a['id'], 'quantity': 100}])
    estimate = datetime(2026, 2, 1, tzinfo=timezone.utc)
    deadline = estimate + timedelta(days=1)
    with factory() as db:
        db.get(Setting, 'alerts').data = {'overdue_days': 1}
        s = db.get(Shipment, 1)
        s.data = {**s.data, 'actual': {'arrival': (estimate-timedelta(days=1)).isoformat()},
                  'estimated': {'clearance': estimate.isoformat(), 'warehouse': (estimate+timedelta(days=5)).isoformat()}}
        assert update_alerts(db, deadline) == ([], [])
        alerts, missing = update_alerts(db, deadline+timedelta(microseconds=1))
        assert len(alerts) == 1 and alerts[0]['node'] == 'clearance'
        assert alerts[0]['deadline'] == deadline.isoformat() and not missing
        stored = db.scalar(select(Alert).where(Alert.node == 'clearance'))
        assert stored.data['state'] == 'overdue'
        s.data = {**s.data, 'actual': {**s.data['actual'], 'clearance': deadline.isoformat()}}
        assert update_alerts(db, deadline+timedelta(seconds=1)) == ([], [])
        assert stored.data['state'] == 'resolved'
        s.data = {**s.data, 'actual': {'arrival': estimate.isoformat()}, 'cancelled': True}
        assert update_alerts(db, deadline+timedelta(days=10)) == ([], [])
