"""Read-only provider adapters. Secrets are server environment variables only."""
import copy
import hashlib
import json
import os
import time
from datetime import datetime, timedelta, timezone
import httpx
from pydantic import ValidationError
from sqlalchemy import select
from .db import Carrier, Order, Shipment, RawRecord, WaybillMatch, now
from .domain import fail, dt, audit, save_order, active_allocations, TZ
from .schemas import OrderIn, TrackIn
from .rules import add_track

ENV = {'lingxing': ['LINGXING_GATEWAY_URL', 'LINGXING_GATEWAY_TOKEN'], 'czgj': ['T6_CODE', 'T6_TOKEN'], 'huoxing': ['HUOXING_TOKEN']}


def configuration():
    return [{'provider': p, 'configured': all(os.getenv(k) for k in keys), 'required': keys} for p, keys in ENV.items()]


def request(url, body, headers=None):
    try:
        r = httpx.post(url, json=body, headers=headers, timeout=25)
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError):
        fail('第三方接口通信失败或响应格式无效，请检查网络及接口配置')


def czgj(path, datas, page=None):
    if not os.getenv('T6_CODE') or not os.getenv('T6_TOKEN'):
        fail('缺少创展接口凭据：T6_CODE、T6_TOKEN')
    body = {'authorization': {'code': os.environ['T6_CODE'], 'token': os.environ['T6_TOKEN']}, 'datas': datas}
    if page:
        body['page'] = {'page': page, 'limit': 100}
    data = request('https://czgj.t6soft.com/api/'+path, body)
    if data.get('code') != 0:
        fail('创展接口拒绝请求，请检查客户编码、凭据和查询权限')
    return data


def huoxing(path, shipment):
    if not os.getenv('HUOXING_TOKEN'):
        fail('缺少火星接口凭据：HUOXING_TOKEN')
    data = request('https://szclkj.nextsls.com/api/v5/shipment/'+path, {'time': int(time.time()), 'shipment': shipment}, {'Authorization': 'Bearer '+os.environ['HUOXING_TOKEN']})
    if data.get('status') != 1:
        fail('火星接口拒绝请求，请检查凭据、运单号和查询权限')
    return data


def aware_time(value, utc8=False):
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
        return datetime.fromtimestamp(float(value), timezone.utc).isoformat()
    try:
        parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        if not parsed.tzinfo and not utc8:
            fail('轨迹时区不明确，需人工确认后录入')
        return (parsed if parsed.tzinfo else parsed.replace(tzinfo=TZ)).astimezone(timezone.utc).isoformat()
    except (ValueError, TypeError, OverflowError):
        fail('轨迹时间格式错误，需人工确认')


def sync_tracks(db, s, actor):
    if not s.waybill:
        fail('尚未填写运单号，可继续人工维护轨迹')
    c = db.get(Carrier, s.carrier_id)
    provider = c.data['provider']
    events = []
    if provider == 'czgj':
        payload = czgj('track', {'waybillnumber': [s.waybill]})
        row = next((r for r in payload.get('data', []) if r.get('waybillnumber') == s.waybill or r.get('searchNumber') == s.waybill), None)
        if not row or row.get('errormsg'):
            fail('未返回匹配运单的有效轨迹')
        for event in row.get('trackItems', []):
            if not event.get('trackdate_utc8'):
                fail('缺少明确为东八区的轨迹时间，需人工确认')
            events.append(TrackIn(time=aware_time(event['trackdate_utc8'], True), text=event['info'], location=event.get('location') or ''))
        for sub, traces in row.get('subOrderTrackItems', {}).items():
            if sub in s.data.get('sub_numbers', []):
                for event in traces:
                    if not event.get('trackdate_utc8'):
                        fail('子单缺少明确时区，需人工确认')
                    events.append(TrackIn(time=aware_time(event['trackdate_utc8'], True), text=event['info'], location=event.get('location') or '', sub_number=sub))
        raw_status, transfer = row.get('orderstatusName'), row.get('tracknumber')
    elif provider == 'huoxing':
        payload = huoxing('get_tracking', {'shipment_id': s.waybill, 'language': 'zh'})
        row = payload.get('data', {}).get('shipment', {})
        if row.get('shipment_id') != s.waybill:
            fail('火星未返回匹配系统运单号的信息')
        for event in row.get('traces', []):
            events.append(TrackIn(time=aware_time(event['time']), text=event['info'], location=event.get('location') or ''))
        raw_status, transfer = row.get('status'), row.get('tracking_number')
    else:
        fail('该承运商仅支持人工维护轨迹')
    # Validate the complete response before persisting any event.
    for event in events:
        add_track(db, s, event, actor, source=provider)
    raw = db.scalar(select(RawRecord).where(RawRecord.provider == provider, RawRecord.external_id == 'track:'+s.waybill))
    if not raw:
        raw = RawRecord(provider=provider, external_id='track:'+s.waybill, data={})
        db.add(raw)
    raw.data, raw.status, raw.synced_at = {'response': payload}, 'synced', now()
    s.data = {**s.data, 'raw_status': raw_status, 'transfer_number': transfer, 'last_sync': now(), 'last_attempt': now(), 'sync_error': None, 'sync_note': None if events else '运单存在，暂无轨迹'}
    audit(db, actor, '同步轨迹', f'shipment:{s.id}', after={'events': len(events), 'provider': provider})
    return len(events)


def upsert_stock(db, stock, actor):
    """Gateway contract: stock_number, status, items: [OrderIn-shaped SKU rows]."""
    number = str(stock.get('stock_number', '')).strip()
    if not number:
        fail('备货单缺少stock_number')
    raw = db.scalar(select(RawRecord).where(RawRecord.provider == 'lingxing', RawRecord.external_id == number))
    if not raw:
        raw = RawRecord(provider='lingxing', external_id=number, data={})
        db.add(raw)
        db.flush()
    raw.synced_at = now()
    digest = hashlib.sha256(json.dumps(stock, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if raw.data.get('acknowledged_hash') == digest:
        return {'stock_number': number, 'status': 'acknowledged', 'issues': len(raw.data.get('issues', []))}
    previous_resolutions = raw.data.get('resolutions', {})
    previous_ignored = raw.data.get('ignored', [])
    raw.data = {'response': copy.deepcopy(stock), 'issues': [], 'resolutions': previous_resolutions, 'ignored': previous_ignored}
    issues, grouped = [], {}
    if stock.get('cancelled'):
        issues.append({'reason': '上游备货单已撤销，请人工处理关联订单'})
    else:
        for index, row in enumerate(stock.get('items', [])):
            try:
                data = OrderIn.model_validate({**{k: stock[k] for k in ('origin', 'destination', 'inbound_number', 'platform', 'owner') if k in stock}, **row, 'stock_number': number})
                if data.sku in grouped:
                    prev = grouped[data.sku]
                    if any(getattr(prev, k) != getattr(data, k) for k in ('name', 'origin', 'destination', 'length', 'width', 'height')):
                        raise ValueError('同SKU基础资料或尺寸不一致，需人工合并确认')
                    prev.quantity += data.quantity
                    prev.box_count += data.box_count
                    prev.weight = prev.weight + data.weight if prev.weight is not None and data.weight is not None else None
                else:
                    grouped[data.sku] = data
            except (ValidationError, ValueError):
                issues.append({'row': index+1, 'sku': row.get('sku'), 'reason': '必填数据缺失、数据非法或同SKU资料不一致'})
        if not stock.get('items'):
            issues.append({'reason': '备货单没有SKU明细'})
        # Stage the whole stock document when any source row is invalid, never create a partial SKU total.
        if not issues:
            existing_orders = db.scalars(select(Order).where(Order.source_system == 'lingxing', Order.stock_number == number).with_for_update()).all()
            for old in existing_orders:
                if old.sku not in grouped and not old.data.get('cancelled'):
                    issues.append({'sku': old.sku, 'reason': '上游SKU已移除，需人工处理历史订单'})
            for sku, body in grouped.items():
                if sku in previous_ignored:
                    continue
                upstream = body.model_dump()
                old = next((o for o in existing_orders if o.sku == sku), None)
                if old:
                    overrides = old.data.get('overrides', {})
                    conflicts = [k for k, v in overrides.items() if upstream.get(k) != old.data.get('upstream', {}).get(k) and upstream.get(k) != v]
                    if old.data.get('cancelled') or conflicts:
                        issues.append({'sku': sku, 'reason': '上游数据与人工修正冲突或订单已取消', 'fields': conflicts})
                        continue
                    merged = OrderIn.model_validate({**upstream, **overrides})
                    if active_allocations(db, order_id=old.id) and any(getattr(merged, k) != (getattr(old, k) if k == 'quantity' else old.data.get(k)) for k in ('quantity', 'origin', 'destination')):
                        issues.append({'sku': sku, 'reason': '已有运输分配，上游数量或线路变更需人工处理'})
                        continue
                    o = save_order(db, merged, actor, existing=old)
                    o.data = {**o.data, 'upstream': upstream, 'stock_status': stock.get('status'), 'last_sync': now()}
                else:
                    o = save_order(db, body, actor, source='lingxing')
                    o.data = {**o.data, 'upstream': upstream, 'stock_status': stock.get('status'), 'last_sync': now()}
    raw.data = {**raw.data, 'issues': issues}
    raw.status = 'pending' if issues else 'synced'
    db.flush()
    return {'stock_number': number, 'status': raw.status, 'issues': len(issues)}


def sync_lingxing(db, actor):
    url, token = os.getenv('LINGXING_GATEWAY_URL'), os.getenv('LINGXING_GATEWAY_TOKEN')
    if not url or not token:
        fail('领星连接未配置。官方文档需要授权，须配置已授权MCP/API网关及字段映射，详见接入说明')
    if not url.startswith('https://') and not url.startswith(('http://127.0.0.1:', 'http://localhost:')):
        fail('领星网关必须使用HTTPS或本机地址')
    count = 0
    for page in range(1, 101):
        payload = request(url.rstrip('/')+'/inbound/list', {'page': page, 'page_size': 100, 'include_cancelled': True}, {'Authorization': 'Bearer '+token})
        rows = payload.get('items')
        if not isinstance(rows, list):
            fail('领星网关列表响应不符合约定格式')
        for item in rows:
            detail = request(url.rstrip('/')+'/inbound/detail', {'stock_number': item['stock_number']}, {'Authorization': 'Bearer '+token})
            upsert_stock(db, detail, actor)
            count += 1
        if not payload.get('has_more', False):
            return count
    fail('领星列表超过100页上限，请缩小网关同步窗口')


def store_waybill(db, provider, waybill, stock, sku, data, quantity=None):
    if not waybill:
        fail('承运商列表缺少有效运单号')
    match = db.scalar(select(WaybillMatch).where(WaybillMatch.provider == provider, WaybillMatch.waybill == waybill, WaybillMatch.stock_number == stock, WaybillMatch.sku == sku))
    candidates = db.scalars(select(Order).where(Order.stock_number == stock, Order.sku == sku)).all() if stock and sku else []
    if not match:
        match = WaybillMatch(provider=provider, waybill=waybill, stock_number=stock, sku=sku, data={})
        db.add(match)
    if match.status != 'confirmed':
        match.status = 'candidate' if len(candidates) == 1 else 'pending'
    # Only a provider adapter with a verified per-SKU mapping may supply quantity.
    # Package counts and waybill totals are not SKU quantities.
    if quantity is not None and (type(quantity) is not int or quantity <= 0):
        fail('承运商商品数量必须为正整数')
    match.data = {**match.data, 'raw': data, 'quantity': quantity, 'candidate_order_ids': [o.id for o in candidates if not o.data.get('cancelled')], 'synced_at': now()}


def sync_waybills(db, provider):
    count = 0
    start = (datetime.now(TZ)-timedelta(days=30)).strftime('%Y-%m-%d 00:00:00')
    end = datetime.now(TZ).strftime('%Y-%m-%d %H:%M:%S')
    for page in range(1, 101):
        if provider == 'czgj':
            payload = czgj('order/pageOrders', {'datatype': '2', 'begcreatedate': start, 'endcreatedate': end}, page)
            rows = payload.get('data')
        elif provider == 'huoxing':
            payload = huoxing('list', {'page': page, 'page_size': 100, 'start_updated': start, 'end_updated': end})
            rows = payload.get('data', {}).get('shipment')
        else:
            fail('领星不支持承运商运单列表同步')
        if not isinstance(rows, list):
            fail('承运商列表响应格式错误')
        for row in rows:
            if provider == 'czgj':
                # These reference fields are not a documented stock+SKU mapping. Do not guess.
                store_waybill(db, provider, row['waybillnumber'], '', '', row)
            else:
                skus = {str(d['sku']) for p in row.get('parcels', []) for d in p.get('declarations', []) if d.get('sku')}
                for sku in skus or {''}:
                    store_waybill(db, provider, row['shipment_id'], str(row.get('client_reference') or ''), sku, row)
            count += 1
        db.flush()
        if len(rows) < 100:
            return count
        if provider == 'czgj' and page*100 >= payload.get('count', page*100+1):
            return count
    fail('运单列表超过100页，请缩小同步日期范围')
