import copy
import uuid
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import select, text, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from .db import Order, Shipment, Allocation, Carrier, DailySequence, Audit, Alert, Setting, now

TZ = timezone(timedelta(hours=8))
NODES = ['received', 'departure', 'arrival', 'clearance', 'warehouse']
LABELS = dict(zip(NODES, ['已收货', '已发出', '已到港/到站', '清关完成', '已到仓']))
STATES = ['待关联运单', '部分关联', '待发出', '运输中', '已到港/到站', '清关完成', '部分到仓', '全部到仓', '历史关联待核对', '已取消']
DAYS = ['departure_days', 'transit_days', 'clearance_days', 'delivery_days']


def fail(message, status=400):
    raise HTTPException(status, message)


def dt(value):
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return (parsed if parsed.tzinfo else parsed.replace(tzinfo=TZ)).astimezone(timezone.utc)
    except (TypeError, ValueError, AttributeError):
        fail('时间格式无效，请使用ISO日期时间')


def utc(value):
    return dt(value).isoformat()


def get(db, model, ident):
    obj = db.scalar(select(model).where(model.id == ident).with_for_update())
    if not obj:
        fail('记录不存在', 404)
    return obj


def audit(db, user, action, entity, before=None, after=None):
    db.add(Audit(user=user, action=action, entity=entity, data={'before': before, 'after': after}))


def next_number(db):
    day = datetime.now(TZ).strftime('%Y%m%d')
    insert = pg_insert if db.bind.dialect.name == 'postgresql' else sqlite_insert
    value = db.scalar(insert(DailySequence).values(day=day, value=1).on_conflict_do_update(index_elements=['day'], set_={'value': DailySequence.value + 1}).returning(DailySequence.value))
    if value > 9999:
        fail('当日订单流水号已达9999，请联系管理员', 409)
    return f'WL{day}{value:04d}'


def active_allocations(db, order_id=None, shipment_id=None):
    stmt = select(Allocation).join(Shipment).where(Shipment.data['cancelled'].as_boolean() == False)  # noqa: E712
    if order_id is not None:
        stmt = stmt.where(Allocation.order_id == order_id)
    if shipment_id is not None:
        stmt = stmt.where(Allocation.shipment_id == shipment_id)
    return db.scalars(stmt).all()


def shipment_state(s):
    if s.data.get('cancelled'):
        return '已取消'
    actual = s.data.get('actual', {})
    for n, label in [('warehouse', '全部到仓'), ('clearance', '清关完成'), ('arrival', '已到港/到站'), ('departure', '运输中')]:
        if actual.get(n):
            return label
    return '待发出'


def logistics_summary(states):
    """Display the furthest active waybill stage, qualifying mixed stages."""
    progress = ['待发出', '运输中', '已到港/到站', '清关完成', '全部到仓']
    active = [s for s in states if s in progress]
    if not active:
        return '待关联运单'
    latest = max(active, key=progress.index)
    if len(set(active)) == 1:
        return {'已到港/到站': '已到港', '清关完成': '已清关'}.get(latest, latest)
    return {'运输中': '部分发出', '已到港/到站': '部分到港', '清关完成': '部分清关', '全部到仓': '部分到仓'}[latest]


def shipment_exception(s, instant=None):
    """List exception: strictly past the next stage's estimated time."""
    if s.data.get('cancelled') or s.data.get('actual', {}).get('warehouse'):
        return {'exception_state': '正常', 'next_node': None, 'next_estimated': None}
    actual = s.data.get('actual', {})
    if not any(actual.get(node) for node in NODES):
        return {'exception_state': '正常', 'next_node': None, 'next_estimated': None}
    node = next((n for n in NODES[1:] if not any(actual.get(later) for later in NODES[NODES.index(n):])), None)
    estimated = s.data.get('estimated', {}).get(node) if node else None
    state = '超时' if estimated and (instant or datetime.now(timezone.utc)) > dt(estimated) else '待补充时效' if node and not estimated else '正常'
    return {'exception_state': state, 'next_node': node, 'next_estimated': estimated}


def order_view(db, o):
    allocations = active_allocations(db, order_id=o.id)
    shipments = [db.get(Shipment, a.shipment_id) for a in allocations]
    allocated = sum(a.quantity for a in allocations)
    delivered = sum(a.quantity for a, s in zip(allocations, shipments) if shipment_state(s) == '全部到仓')
    legacy_conflict = allocated > o.quantity or any(a.quantity <= 0 for a in allocations)
    state = '待关联运单'
    if o.data.get('cancelled'):
        state = '已取消'
    elif legacy_conflict:
        state = '历史关联待核对'
    elif delivered == o.quantity:
        state = '全部到仓'
    elif delivered:
        state = '部分到仓'
    elif 0 < allocated < o.quantity:
        state = '部分关联'
    elif shipments:
        progress = ['待发出', '运输中', '已到港/到站', '清关完成', '全部到仓']
        state = min((shipment_state(s) for s in shipments), key=progress.index)
    d = {k: v for k, v in o.data.items() if k not in ('upstream', 'overrides')}
    dims = [d.get(k) for k in ('length', 'width', 'height')]
    volume = round(dims[0]*dims[1]*dims[2]/1000000*d.get('box_count', 0), 6) if all(v is not None for v in dims) else None
    links = [{'shipment_id': s.id, 'number': s.number, 'waybill': s.waybill, 'carrier_name': db.get(Carrier, s.carrier_id).data['name'], 'quantity': a.quantity, 'state': shipment_state(s)} for a, s in zip(allocations, shipments)]
    logistics_state = '已取消' if o.data.get('cancelled') else '历史关联待核对' if legacy_conflict else logistics_summary([a['state'] for a in links])
    if logistics_state == '全部到仓' and delivered < o.quantity:
        logistics_state = '部分到仓'
    d['logistics_state'] = logistics_state
    exceptions = [shipment_exception(s) for s in shipments]
    d['exception_state'] = '超时' if any(v['exception_state'] == '超时' for v in exceptions) else '待补充时效' if any(v['exception_state'] == '待补充时效' for v in exceptions) else '正常' if shipments else '—'
    return {**d, 'id': o.id, 'number': o.number, 'source_system': o.source_system, 'stock_number': o.stock_number, 'sku': o.sku, 'quantity': o.quantity, 'allocated': allocated, 'unallocated': max(0, o.quantity-allocated), 'delivered': delivered, 'allocation_state': '已取消' if o.data.get('cancelled') else '待核对' if legacy_conflict else '待关联运单' if not allocated else '部分关联' if allocated < o.quantity else '全部关联', 'allocations': links, 'source': 'ERP同步' if o.source_system == 'lingxing' else '手工创建', 'state': state, 'waybill': shipments[0].waybill if len(shipments) == 1 else None, 'waybills': list(dict.fromkeys(s.waybill for s in shipments if s.waybill)), 'carrier_name': '、'.join(dict.fromkeys(a['carrier_name'] for a in links)) or None, 'legacy_conflict': legacy_conflict, 'volume': volume, 'created_at': o.created_at, 'shipment_ids': [s.id for s in shipments]}


def shipment_view(db, s):
    allocations = db.scalars(select(Allocation).where(Allocation.shipment_id == s.id)).all()
    orders = [db.get(Order, a.order_id) for a in allocations]
    c = db.get(Carrier, s.carrier_id)
    return {**s.data, **shipment_exception(s), 'id': s.id, 'number': s.number, 'carrier_id': s.carrier_id, 'carrier_name': c.data['name'], 'provider': c.data['provider'], 'waybill': s.waybill, 'state': shipment_state(s), 'created_at': s.created_at, 'quantity': sum(a.quantity for a in allocations), 'order_ids': [o.id for o in orders], 'stock_numbers': list(dict.fromkeys(o.stock_number for o in orders)), 'allocations': [{'allocation_id': a.id, 'order_id': o.id, 'number': o.number, 'source_system': o.source_system, 'stock_number': o.stock_number, 'sku': o.sku, 'quantity': a.quantity} for a, o in zip(allocations, orders)]}


def save_order(db, body, actor, existing=None, source='manual'):
    d = body.model_dump()
    if existing:
        if db.bind.dialect.name == 'sqlite':
            db.execute(update(Order).where(Order.id == existing.id).values(quantity=Order.quantity))
            db.refresh(existing)
        before = order_view(db, existing)
        if existing.data.get('cancelled'):
            fail('已取消订单不可修改')
        allocated = sum(a.quantity for a in active_allocations(db, order_id=existing.id))
        if allocated and any(getattr(existing, k) != d[k] for k in ('stock_number', 'sku', 'quantity')):
            fail('已分配运输的订单不可修改备货单号、SKU或数量', 409)
        if allocated and any(existing.data[k] != d[k] for k in ('origin', 'destination')):
            fail('已分配运输的订单不可修改仓库', 409)
        if existing.source_system == 'lingxing' and (existing.stock_number != d['stock_number'] or existing.sku != d['sku']):
            fail('ERP订单不可修改业务唯一标识')
        extra = {k: existing.data[k] for k in ('upstream', 'overrides', 'stock_status') if k in existing.data}
        if existing.source_system == 'lingxing':
            overrides = dict(extra.get('overrides', {}))
            for k, v in d.items():
                if v != before.get(k):
                    overrides[k] = v
            extra['overrides'] = overrides
        o = existing
        o.stock_number, o.sku, o.quantity = d['stock_number'], d['sku'], d['quantity']
        o.data = {**d, **extra, 'cancelled': False}
    else:
        before = None
        o = Order(number=next_number(db), source_system=source, stock_number=d['stock_number'], sku=d['sku'], quantity=d['quantity'], data={**d, 'cancelled': False})
        db.add(o)
    db.flush()
    audit(db, actor, '修改订单' if existing else '创建SKU订单', f'order:{o.id}', before, order_view(db, o))
    return o


def recompute_estimates(data):
    anchor = dt(data['planned_handover'])
    for node, days in zip(NODES[1:], DAYS):
        if not data.get('locks', {}).get(node) and not data.get('actual', {}).get(node):
            data.setdefault('estimated', {})[node] = (anchor + timedelta(days=data['service'][days])).isoformat()
        value = data.get('actual', {}).get(node) or data.get('estimated', {}).get(node)
        if value:
            anchor = dt(value)
    return data


def allocate_orders(db, shipment, items, actor):
    """Lock orders in stable order and validate all quantities before writing."""
    if shipment.data.get('cancelled'):
        fail('已取消运单不可关联商品', 409)
    ids = [a.order_id for a in items]
    if db.bind.dialect.name == 'sqlite':
        db.execute(update(Order).where(Order.id.in_(ids)).values(quantity=Order.quantity))
    orders = {ident: get(db, Order, ident) for ident in sorted(ids)}
    route = (shipment.data['origin'], shipment.data['destination'])
    for item in items:
        o = orders[item.order_id]
        if o.data.get('cancelled') or (o.data['origin'], o.data['destination']) != route:
            fail('合单必须使用同一发货仓及目的仓，且订单未取消')
        used = active_allocations(db, order_id=o.id)
        if any(a.shipment_id == shipment.id for a in used):
            fail('该商品已关联此运单，请勿重复关联', 409)
        remaining = o.quantity - sum(a.quantity for a in used)
        if item.quantity > remaining:
            fail(f'{o.stock_number} / {o.sku}待关联数量为{max(0, remaining)}件，本次运输数量超出可关联数量', 409)
    for item in items:
        a = Allocation(shipment_id=shipment.id, order_id=item.order_id, quantity=item.quantity)
        db.add(a)
        audit(db, actor, '关联运单及运输数量', f'order:{item.order_id}', after={'shipment_id': shipment.id, 'quantity': item.quantity})
    db.flush()


def create_shipment(db, body, actor):
    carrier = get(db, Carrier, body.carrier_id)
    if not carrier.data['active']:
        fail('承运商已停用')
    # PostgreSQL uses row locks; SQLite requires a write reservation before reading totals.
    ids = body.order_ids if body.order_ids is not None else [a.order_id for a in body.allocations]
    if db.bind.dialect.name == 'sqlite':
        db.execute(update(Order).where(Order.id.in_(ids)).values(quantity=Order.quantity))
    orders = {ident: get(db, Order, ident) for ident in sorted(ids)}
    routes = {(o.data['origin'], o.data['destination']) for o in orders.values()}
    if len(routes) != 1 or any(o.data.get('cancelled') for o in orders.values()):
        fail('合单必须使用同一发货仓及目的仓，且订单未取消')
    origin, destination = next(iter(routes))
    service = next((v for v in carrier.data['services'] if v['name'] == body.service_name), None)
    if not service:
        fail('请选择该承运商已维护的国家地区、物流方式和清关方式')
    from .schemas import AllocationIn
    # Retain whole-order semantics for legacy clients; never infer partial quantities.
    items = body.allocations if body.allocations is not None else [AllocationIn(order_id=o.id, quantity=o.quantity) for o in orders.values()]
    d = recompute_estimates({'service': copy.deepcopy(service), 'origin': origin, 'destination': destination, 'planned_handover': utc(body.planned_handover), 'actual': {}, 'estimated': {}, 'locks': {}, 'manual_actual': [], 'sub_numbers': body.sub_numbers, 'cancelled': False, 'notes': body.notes})
    s = Shipment(number='YS'+datetime.now(TZ).strftime('%Y%m%d')+uuid.uuid4().hex[:8].upper(), carrier_id=carrier.id, waybill=body.waybill, data=d)
    db.add(s)
    db.flush()
    allocate_orders(db, s, items, actor)
    audit(db, actor, '创建运输及数量关联', f'shipment:{s.id}', after=body.model_dump())
    return s


def current_node(s):
    if s.data.get('cancelled'):
        return None
    for node in ('departure', 'arrival', 'clearance', 'warehouse'):
        if not any(s.data.get('actual', {}).get(n) for n in NODES[NODES.index(node):]):
            return node
    return None


def update_alerts(db, instant=None):
    if db.bind.dialect.name == 'postgresql':
        db.execute(text('SELECT pg_advisory_xact_lock(8619442)'))
    instant = instant or datetime.now(timezone.utc)
    setting = db.get(Setting, 'alerts')
    threshold = setting.data.get('overdue_days', 0) if setting else 0
    alerts, missing = [], []
    for s in db.scalars(select(Shipment)).all():
        node = current_node(s)
        estimated = s.data.get('estimated', {}).get(node) if node else None
        state = 'resolved'
        view = shipment_view(db, s)
        if node and not estimated:
            missing.append({'shipment_id': s.id, 'number': s.number, 'node': node, 'order_ids': view['order_ids']})
        deadline = dt(estimated) + timedelta(days=threshold) if estimated else None
        if deadline is not None and instant > deadline:
            state = 'overdue'
        for n in ('departure', 'arrival', 'clearance', 'warehouse'):
            old = db.scalar(select(Alert).where(Alert.shipment_id == s.id, Alert.node == n))
            payload = {'state': state if n == node else 'resolved', 'estimated': estimated if n == node else None, 'deadline': deadline.isoformat() if n == node and deadline else None, 'grace_days': threshold, 'updated_at': now()}
            if old is None and payload['state'] != 'resolved':
                old = Alert(shipment_id=s.id, node=n, data=payload)
                db.add(old)
                audit(db, 'system', '预警变更', f'alert:{s.id}:{n}', after=payload)
            elif old and (old.data['state'], old.data.get('estimated'), old.data.get('deadline'), old.data.get('grace_days')) != (payload['state'], payload['estimated'], payload['deadline'], payload['grace_days']):
                audit(db, 'system', '预警变更', f'alert:{s.id}:{n}', old.data, payload)
                old.data = payload
        if state != 'resolved':
            alerts.append({'shipment_id': s.id, 'number': s.number, 'waybill': s.waybill, 'carrier_id': s.carrier_id, 'carrier_name': view['carrier_name'], 'order_ids': view['order_ids'], 'node': node, 'state': state, 'estimated': estimated, 'deadline': deadline.isoformat(), 'grace_days': threshold, 'overdue_days': round((instant-deadline).total_seconds()/86400, 4)})
    db.flush()
    return alerts, missing
