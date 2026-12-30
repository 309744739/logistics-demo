"""Configurable regions, internal modes and exact carrier service mappings."""
import copy
from pydantic import Field, model_validator
from sqlalchemy import select, update

from .db import Setting, Carrier, Shipment
from .schemas import CleanModel, ServiceIn
from .domain import fail, audit

KEY = 'business:logistics'
REGIONS = ['美国西部', '美国中部', '美国东部', '墨西哥']
MODES = ['美森快船', '美森加班', '普船', '以星快船', '空运经济', '空运快线', '经济普船', '限时达', '空运']
LEGACY = ['海运', '铁路', '陆运', '快递']


class Option(CleanModel):
    name: str = Field(min_length=1, max_length=100)
    active: bool = True


class Mapping(CleanModel):
    carrier_id: int = Field(gt=0)
    source_field: str = Field(default='service_name', min_length=1, max_length=100, pattern=r'^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)*$')
    source_mode: str = Field(min_length=1, max_length=200)
    internal_mode: str = Field(min_length=1, max_length=100)
    active: bool = True


class ConfigIn(CleanModel):
    revision: int = Field(ge=0)
    regions: list[Option] = Field(min_length=1, max_length=200)
    modes: list[Option] = Field(min_length=1, max_length=200)
    mappings: list[Mapping] = Field(default_factory=list, max_length=2000)

    @model_validator(mode='after')
    def unique(self):
        for items in [self.regions, self.modes]:
            if len({v.name for v in items}) != len(items):
                raise ValueError('配置名称不可重复')
        keys = [(m.carrier_id, m.source_mode) for m in self.mappings]
        if len(set(keys)) != len(keys):
            raise ValueError('同一承运商的外部服务方式不可重复')
        return self


def get_config(db):
    row = db.get(Setting, KEY)
    if row:
        return copy.deepcopy(row.data)
    regions, modes = REGIONS[:], MODES[:]
    for carrier in db.scalars(select(Carrier)):
        for s in carrier.data.get('services', []):
            if s.get('region') and s['region'] not in regions:
                regions.append(s['region'])
            if s.get('mode') and s['mode'] not in modes:
                modes.append(s['mode'])
    for shipment in db.scalars(select(Shipment)):
        s = shipment.data.get('service', {})
        if s.get('region') and s['region'] not in regions:
            regions.append(s['region'])
        if s.get('mode') and s['mode'] not in modes:
            modes.append(s['mode'])
    return {'revision': 0, 'regions': [{'name': v, 'active': True} for v in regions], 'modes': [{'name': v, 'active': v not in LEGACY} for v in modes], 'mappings': []}


def save_config(db, body, actor):
    old = get_config(db)
    region_names = {v.name for v in body.regions}
    mode_names = {v.name for v in body.modes}
    active_modes = {v.name for v in body.modes if v.active}
    carrier_ids = set(db.scalars(select(Carrier.id)))
    for m in body.mappings:
        if m.carrier_id not in carrier_ids:
            fail('映射中的承运商不存在')
        if m.internal_mode not in mode_names or (m.active and m.internal_mode not in active_modes):
            fail('启用映射必须选择启用的内部运输方式')
    for record in list(db.scalars(select(Carrier))) + list(db.scalars(select(Shipment))):
        services = record.data.get('services', []) if isinstance(record, Carrier) else [record.data.get('service', {})]
        for s in services:
            if s.get('region') and s['region'] not in region_names:
                fail(f"国家地区“{s['region']}”已有业务引用，请停用而非删除", 409)
            if s.get('mode') and s['mode'] not in mode_names:
                fail(f"内部运输方式“{s['mode']}”已有业务引用，请停用而非删除", 409)
    if old['revision'] != body.revision:
        fail('配置已被更新，请刷新后重新编辑', 409)
    data = {**body.model_dump(), 'revision': body.revision + 1}
    if db.get(Setting, KEY):
        result = db.execute(update(Setting).where(Setting.key == KEY, Setting.data['revision'].as_integer() == body.revision).values(data=data))
        if result.rowcount != 1:
            fail('配置已被更新，请刷新后重新编辑', 409)
    else:
        db.add(Setting(key=KEY, data=data))
    audit(db, actor, '维护业务配置', KEY, old, data)
    db.flush()
    return data


def active_names(config, kind):
    return [v['name'] for v in config[kind] if v['active']]


def normalize_services(db, services, carrier_id=None, previous=None):
    config = get_config(db)
    old = previous or []
    result, keys = [], set()
    for service in services:
        d = service.model_dump() if hasattr(service, 'model_dump') else dict(service)
        original = next((s for s in old if (s.get('region', ''), s['mode'], s['customs']) == (d.get('region', ''), d['mode'], d['customs'])), None)
        external = d.get('carrier_service', '')
        mapping = next((m for m in config['mappings'] if m['active'] and m['carrier_id'] == carrier_id and m['source_mode'] == (external or d['mode'])), None)
        if mapping:
            d['carrier_service'] = external or d['mode']
            d['mode'] = mapping['internal_mode']
        elif external and not (original and original.get('carrier_service') == external):
            fail(f'承运商服务方式“{external}”未配置映射，请先在业务配置中维护')
        if d.get('region') not in active_names(config, 'regions') and not (original and original.get('region', '') == d.get('region', '')):
            if d.get('region'):  # empty legacy region remains compatible
                fail(f"国家地区“{d['region']}”未启用，请先在业务配置中维护", 422)
        if d['mode'] not in active_names(config, 'modes') and not original:
            # Existing legacy clients remain valid for the original built-in modes.
            if d['mode'] not in LEGACY or config['revision'] > 0:
                fail(f"内部运输方式“{d['mode']}”未启用，请先在业务配置中维护", 422)
        parsed = ServiceIn.model_validate(d).model_dump()
        key = (parsed['region'], parsed['mode'], parsed['customs'])
        if key in keys:
            fail('映射后国家地区、内部运输方式和清关方式组合重复')
        keys.add(key)
        result.append(parsed)
    return result


def service_suggestions(db, provider, raw):
    """Use only explicitly configured fields; never infer from an ID or name."""
    config = get_config(db)
    carriers = {c.id: c for c in db.scalars(select(Carrier)) if c.data.get('provider') == provider and c.data.get('active')}
    result = []
    for m in config['mappings']:
        if not m['active'] or m['carrier_id'] not in carriers or m['internal_mode'] not in active_names(config, 'modes'):
            continue
        value = raw
        for key in m['source_field'].split('.'):
            value = value.get(key) if isinstance(value, dict) else None
        if not isinstance(value, str) or value.strip() != m['source_mode']:
            continue
        c = carriers[m['carrier_id']]
        result.append({**m, 'carrier_name': c.data['name'], 'service_names': [s['name'] for s in c.data.get('services', []) if s['mode'] == m['internal_mode'] and s.get('region') in active_names(config, 'regions')]})
    return result
