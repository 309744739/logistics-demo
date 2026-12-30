"""Idempotent V1.1 carrier configuration upgrade; shipment snapshots stay historical."""
from sqlalchemy import select
from .db import Carrier, Setting, Shipment
from .domain import audit


def upgrade_carriers(db):
    if db.get(Setting, 'upgrade:carrier-customs-v1.1'):
        return
    for c in db.scalars(select(Carrier)):
        services, keys, conflicts = [], set(), []
        for original in c.data.get('services', []):
            v = {k: value for k, value in original.items() if k not in ('origin', 'destination')}
            v['name'] = v['mode'] + ' · ' + v['customs']
            key = v['customs']
            if key in keys:
                conflicts.append(original)
                continue
            keys.add(key)
            services.append(v)
        before = c.data
        c.data = {**c.data, 'services': services}
        if conflicts:
            c.data = {**c.data, 'service_upgrade_review': conflicts}
        audit(db, 'system', '时效升级为运输方与清关方式，旧配置保留审计', f'carrier:{c.id}', before, c.data)
    db.add(Setting(key='upgrade:carrier-customs-v1.1', data={'version': '1.1'}))


def upgrade_days(db):
    if db.get(Setting, 'upgrade:days-overdue-v1.3'):
        return
    def convert(value):
        result = dict(value)
        for stage in ('departure', 'transit', 'clearance', 'delivery'):
            old, new = stage+'_hours', stage+'_days'
            if old in result:
                result.setdefault(new, result[old]/24)
                result.pop(old)
        return result
    for c in db.scalars(select(Carrier)):
        before = c.data
        c.data = {**c.data, 'services': [convert(v) for v in c.data.get('services', [])], **({'service_upgrade_review': [convert(v) for v in c.data['service_upgrade_review']]} if c.data.get('service_upgrade_review') else {})}
        audit(db, 'system', '时效小时转换为天，原时长不变', f'carrier:{c.id}', before, c.data)
    for s in db.scalars(select(Shipment)):
        if s.data.get('service'):
            s.data = {**s.data, 'service': convert(s.data['service'])}
    setting = db.get(Setting, 'alerts')
    if setting:
        before = setting.data
        setting.data = {'overdue_days': before.get('overdue_days', before.get('lead_hours', 0)/24)}
        audit(db, 'system', '预警改为超时宽限天数', 'settings:alerts', before, setting.data)
    else:
        db.add(Setting(key='alerts', data={'overdue_days': 0}))
    db.add(Setting(key='upgrade:days-overdue-v1.3', data={'version': '1.3'}))
