from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from .db import Order, User, Carrier, Rule
from .auth import hash_password
from .schemas import OrderIn, ShipmentIn, TrackIn
from .domain import save_order, create_shipment, update_alerts
from .rules import add_track
from .integrations import upsert_stock, store_waybill


def seed(db):
    if db.scalar(select(Order)) or db.scalar(select(Carrier)):
        return
    for username, name, role in [('operator', '物流操作员', 'operator'), ('finance', '财务专员', 'finance'), ('viewer', '业务观察员', 'viewer')]:
        if not db.scalar(select(User).where(User.username == username)):
            db.add(User(username=username, name=name, role=role, password_hash=hash_password('Demo2026!logistics')))
    carriers = []
    for code, name, provider, mode, hours in [('CZGJ', '创展国际物流', 'czgj', '海运', 360), ('HUOXING', '火星物流', 'huoxing', '空运', 96), ('MANUAL', '国际铁路专线', 'manual', '铁路', 240)]:
        c = Carrier(code=code, data={'name': name, 'provider': provider, 'contact': '业务客服', 'phone': '', 'active': True, 'notes': '演示档案；真实同步需配置凭据', 'services': [{'name': mode+' · 双清包税', 'mode': mode, 'customs': '双清包税', 'departure_days': 1, 'transit_days': hours/24, 'clearance_days': 2, 'delivery_days': 3}]})
        db.add(c)
        carriers.append(c)
    for name, node, pattern in [('已收货', 'received', '已收货|货物入库|picked up'), ('已发出', 'departure', '已开船|已起飞|已发出|departed'), ('到港到站', 'arrival', '已到港|已到站|arrived at port'), ('清关完成', 'clearance', '清关完成|customs cleared'), ('全部到仓', 'warehouse', '已到仓|已签收|delivered')]:
        db.add(Rule(data={'name': name, 'node': node, 'pattern': pattern, 'exclude': '预计|计划|未签收|未到仓|not delivered', 'regex': False, 'priority': 100, 'carrier_id': None, 'active': True}))
    db.flush()
    instant = datetime.now(timezone.utc)
    products = [('LED-LIGHT-01', '便携式露营灯'), ('CUP-600-BK', '不锈钢保温杯'), ('BAG-TRAVEL-02', '轻量旅行收纳包'), ('HUB-USB-07', '七合一拓展坞'), ('MAT-YOGA-03', '环保瑜伽垫'), ('STAND-PHONE', '折叠手机支架')]
    for index in range(18):
        sku, name = products[index%6]
        stock = f'DEMO-BH{index//2+1:04d}'
        body = OrderIn(stock_number=stock, sku=sku, name=name, quantity=200+index*20, origin='深圳备货仓', destination='美国西部仓', platform=['Amazon', 'TikTok', 'Shopify'][index%3], owner=['林晓', '陈宇', '张敏'][index%3], box_count=10+index, weight=120+index*12, length=40, width=30, height=35, inbound_number=f'FBA-DEMO-{index:04d}', notes='演示数据')
        o = save_order(db, body, 'demo', source='lingxing' if index%3 == 0 else 'manual')
        o.created_at = (instant-timedelta(days=index%14)).isoformat()
        if index%3 == 0:
            o.data = {**o.data, 'stock_status': 50, 'upstream': body.model_dump(), 'overrides': {}}
        if index < 15:
            c = carriers[index%3]
            s = create_shipment(db, ShipmentIn(carrier_id=c.id, service_name=c.data['services'][0]['name'], waybill=f'DEMO-{c.code}-{index:04d}', order_ids=[o.id], planned_handover=(instant-timedelta(days=12)).isoformat(), sub_numbers=[]), 'demo')
            stage = index%5
            events = [('departure', '货物已发出', instant-timedelta(days=10)), ('arrival', '货物已到港', instant-timedelta(days=3)), ('clearance', '清关完成', instant-timedelta(days=2)), ('warehouse', '货物已到仓', instant-timedelta(days=1))]
            for node, text, timestamp in events[:stage]:
                add_track(db, s, TrackIn(time=timestamp.isoformat(), text=text), 'demo')
            current = 'departure' if stage == 0 else 'arrival' if stage == 1 else 'warehouse'
            if stage < 4:
                s.data = {**s.data, 'estimated': {**s.data['estimated'], current: (instant+timedelta(hours=-8-index if index%2 else 10)).isoformat()}, 'locks': {current: True}}
    upsert_stock(db, {'stock_number': 'DEMO-PENDING-01', 'origin': '深圳备货仓', 'destination': '美国西部仓', 'items': [{'sku': 'NEW-SKU', 'quantity': 120}]}, 'demo')
    store_waybill(db, 'czgj', 'DEMO-UNMATCHED-001', '', '', {'customernumber1': '待核对备货单', 'customernumber2': '待核对SKU'})
    update_alerts(db)
