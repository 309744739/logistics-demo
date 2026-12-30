import copy
import hashlib
import io
import os
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime, date, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from fastapi import FastAPI, Depends, Request, UploadFile, File, HTTPException
from fastapi.responses import JSONResponse, FileResponse, StreamingResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from openpyxl import Workbook, load_workbook
from sqlalchemy import select, delete
from sqlalchemy.exc import IntegrityError
from .db import Base, engine, SessionLocal, User, SessionToken, Carrier, Order, Shipment, Allocation, Track, Rule, Audit, Setting, RawRecord, WaybillMatch, SyncJob, now
from .auth import database, current_user, operation, finance, admin, hash_password, verify
from .domain import fail, get, dt, audit, save_order, order_view, shipment_view, create_shipment, allocate_orders, active_allocations, update_alerts, logistics_summary, STATES, TZ
from .rules import add_track, milestone, matching_rule, validate_rule, refresh_actual
from . import schemas as S
from .integrations import configuration, upsert_stock, request as provider_request
from .jobs import enqueue


@asynccontextmanager
async def lifespan(app):
    with SessionLocal() as db:
        from .upgrade import upgrade_carriers, upgrade_days
        upgrade_carriers(db)
        upgrade_days(db)
        if not db.scalar(select(User)):
            password = os.getenv('CROSSBORDER_ADMIN_PASSWORD')
            if os.getenv('CROSSBORDER_DEMO') == '1':
                password = password or 'Demo2026!logistics'
            if not password or len(password) < 12:
                raise RuntimeError('设置至少12位的CROSSBORDER_ADMIN_PASSWORD；演示使用CROSSBORDER_DEMO=1')
            db.add(User(username='admin', name='系统管理员', role='admin', password_hash=hash_password(password)))
            db.commit()
        if os.getenv('CROSSBORDER_DEMO') == '1':
            from .seed import seed
            seed(db)
            db.commit()
        db.commit()
    yield


app = FastAPI(title='跨境物流管理系统 API', version='1.0.0', lifespan=lifespan)


@app.exception_handler(IntegrityError)
async def conflict(request, exc):
    return JSONResponse(status_code=409, content={'detail': '数据冲突：备货单＋SKU、系统单号、承运商编码、运单号或账号绑定重复，请刷新后重试'})


@app.middleware('http')
async def headers(request, call_next):
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'same-origin'
    if request.url.path.startswith('/api'):
        response.headers['Cache-Control'] = 'no-store'
    return response


def user_view(u):
    return {'id': u.id, 'username': u.username, 'name': u.name, 'role': u.role, 'active': u.active}


def session(db, u):
    token = secrets.token_urlsafe(40)
    db.add(SessionToken(token_hash=hashlib.sha256(token.encode()).hexdigest(), user_id=u.id, expires=(datetime.now(timezone.utc)+timedelta(hours=12)).isoformat()))
    return {'token': token, 'user': user_view(u)}


class Login(BaseModel):
    username: str = Field(max_length=80)
    password: str = Field(max_length=128)


attempts = {}


@app.post('/api/login')
def login(body: Login, request: Request, db=Depends(database)):
    key = request.client.host+':'+body.username
    recent = [v for v in attempts.get(key, []) if time.monotonic()-v < 300]
    if len(recent) >= 10:
        fail('尝试次数过多，请5分钟后重试', 429)
    u = db.scalar(select(User).where(User.username == body.username))
    if not u or not u.active or not verify(body.password, u.password_hash):
        attempts[key] = recent+[time.monotonic()]
        fail('账号或密码错误', 401)
    attempts.pop(key, None)
    return session(db, u)


@app.get('/api/health')
def health():
    return {'status': 'ok', 'name': '跨境物流管理系统'}


@app.get('/api/me')
def me(u=Depends(current_user)):
    return user_view(u)


@app.post('/api/logout')
def logout(request: Request, u=Depends(current_user), db=Depends(database)):
    key = hashlib.sha256(request.headers.get('authorization', '').removeprefix('Bearer ').encode()).hexdigest()
    db.execute(delete(SessionToken).where(SessionToken.token_hash == key))
    return {'ok': True}


@app.get('/api/auth/feishu/start')
def feishu_start(db=Depends(database)):
    app_id, redirect = os.getenv('FEISHU_APP_ID'), os.getenv('FEISHU_REDIRECT_URI')
    if not app_id or not redirect or not os.getenv('FEISHU_APP_SECRET'):
        fail('飞书登录尚未配置，请使用本地账号登录', 503)
    state = secrets.token_urlsafe(32)
    db.add(Setting(key='oauth:'+hashlib.sha256(state.encode()).hexdigest(), data={'expires': (datetime.now(timezone.utc)+timedelta(minutes=10)).isoformat()}))
    response = RedirectResponse('https://accounts.feishu.cn/open-apis/authen/v1/authorize?'+urlencode({'app_id': app_id, 'redirect_uri': redirect, 'state': state}))
    response.set_cookie('feishu_state', state, httponly=True, secure=redirect.startswith('https:'), samesite='lax', max_age=600, path='/api/auth/feishu')
    return response


@app.get('/api/auth/feishu/callback')
def feishu_callback(request: Request, code: str, state: str, db=Depends(database)):
    key = 'oauth:'+hashlib.sha256(state.encode()).hexdigest()
    record = db.scalar(select(Setting).where(Setting.key == key).with_for_update())
    if not record or request.cookies.get('feishu_state') != state or dt(record.data['expires']) < datetime.now(timezone.utc):
        fail('飞书登录状态无效或已过期', 401)
    db.delete(record)
    db.commit()  # State is single use, including failed token exchanges.
    payload = provider_request('https://open.feishu.cn/open-apis/authen/v2/oauth/token', {'grant_type': 'authorization_code', 'client_id': os.environ['FEISHU_APP_ID'], 'client_secret': os.environ['FEISHU_APP_SECRET'], 'code': code, 'redirect_uri': os.environ['FEISHU_REDIRECT_URI']})
    if payload.get('code', 0) != 0 or not payload.get('access_token'):
        fail('飞书授权失败，请重新登录', 401)
    import httpx
    try:
        r = httpx.get('https://open.feishu.cn/open-apis/authen/v1/user_info', headers={'Authorization': 'Bearer '+payload['access_token']}, timeout=25)
        r.raise_for_status()
        identity = r.json()
        if identity.get('code') != 0:
            fail('飞书身份查询失败', 401)
        open_id = identity['data']['open_id']
    except (httpx.HTTPError, KeyError, ValueError):
        fail('飞书身份查询失败', 401)
    u = db.scalar(select(User).where(User.feishu_id == open_id, User.active == True))
    if not u:
        fail('飞书账号未绑定已启用的内部账号，请联系管理员', 403)
    # Browser receives a one-time exchange code rather than a session token in its URL.
    exchange = secrets.token_urlsafe(32)
    db.add(Setting(key='exchange:'+hashlib.sha256(exchange.encode()).hexdigest(), data={'user_id': u.id, 'expires': (datetime.now(timezone.utc)+timedelta(seconds=60)).isoformat()}))
    response = RedirectResponse('/#login?exchange='+exchange)
    response.delete_cookie('feishu_state', path='/api/auth/feishu')
    return response


class Exchange(BaseModel):
    code: str


@app.post('/api/auth/feishu/exchange')
def exchange(body: Exchange, db=Depends(database)):
    key = 'exchange:'+hashlib.sha256(body.code.encode()).hexdigest()
    record = db.scalar(select(Setting).where(Setting.key == key).with_for_update())
    if not record or dt(record.data['expires']) < datetime.now(timezone.utc):
        fail('登录授权已过期', 401)
    u = get(db, User, record.data['user_id'])
    if not u.active:
        fail('账号已停用', 401)
    db.delete(record)
    return session(db, u)


@app.get('/api/users')
def users(u=Depends(admin), db=Depends(database)):
    return [{**user_view(x), 'feishu_id': x.feishu_id} for x in db.scalars(select(User))]


@app.post('/api/users')
def add_user(body: S.UserIn, u=Depends(admin), db=Depends(database)):
    obj = User(username=body.username, name=body.name, password_hash=hash_password(body.password), role=body.role)
    db.add(obj)
    db.flush()
    audit(db, u.username, '创建账号', f'user:{obj.id}', after={'role': obj.role})
    return user_view(obj)


class UserPatch(S.CleanModel):
    active: bool | None = None
    feishu_id: str | None = Field(default=None, max_length=200)


@app.patch('/api/users/{ident}')
def patch_user(ident: int, body: UserPatch, u=Depends(admin), db=Depends(database)):
    obj = get(db, User, ident)
    if body.active is False and obj.id == u.id:
        fail('不能停用当前账号')
    if body.active is not None:
        obj.active = body.active
        if not body.active:
            db.execute(delete(SessionToken).where(SessionToken.user_id == obj.id))
    if 'feishu_id' in body.model_fields_set:
        obj.feishu_id = body.feishu_id or None
    audit(db, u.username, '修改账号', f'user:{ident}', after=body.model_dump(exclude_unset=True))
    return user_view(obj)


@app.get('/api/carriers')
def carriers(u=Depends(current_user), db=Depends(database)):
    return [{'id': c.id, 'code': c.code, **c.data} for c in db.scalars(select(Carrier))]


@app.post('/api/carriers')
def add_carrier(body: S.CarrierIn, u=Depends(operation), db=Depends(database)):
    from .business_config import normalize_services
    data = body.model_dump(exclude={'code'})
    data['services'] = normalize_services(db, body.services)
    c = Carrier(code=body.code, data=data)
    db.add(c)
    db.flush()
    audit(db, u.username, '创建承运商', f'carrier:{c.id}', after=body.model_dump())
    return {'id': c.id}


@app.get('/api/carriers/import-template')
def carrier_import_template(u=Depends(operation), db=Depends(database)):
    from .carrier_import import template_workbook
    from .business_config import get_config
    return excel_response(template_workbook(get_config(db)), 'carrier-import-template.xlsx')


@app.post('/api/carriers/import')
async def carrier_import(file: UploadFile = File(...), u=Depends(operation), db=Depends(database)):
    from .carrier_import import import_carriers
    content = await file.read(5*1024*1024+1)
    result, errors = import_carriers(db, content, u.username)
    if errors:
        return JSONResponse(status_code=422, content={'detail': '整批导入未保存，请修正错误行', 'errors': errors})
    return result


@app.put('/api/carriers/{ident}')
def edit_carrier(ident: int, body: S.CarrierIn, u=Depends(operation), db=Depends(database)):
    from .business_config import normalize_services
    c = get(db, Carrier, ident)
    before = c.data
    data = body.model_dump(exclude={'code'})
    data['services'] = normalize_services(db, body.services, c.id, c.data.get('services', []))
    c.code, c.data = body.code, data
    audit(db, u.username, '修改承运商', f'carrier:{ident}', before, c.data)
    return {'id': ident}


@app.get('/api/business-config')
def business_config(u=Depends(current_user), db=Depends(database)):
    from .business_config import get_config
    return get_config(db)


from .business_config import ConfigIn


@app.put('/api/business-config')
def update_business_config(body: ConfigIn, u=Depends(operation), db=Depends(database)):
    from .business_config import save_config
    return save_config(db, body, u.username)


def filtered(db, q='', source='', sku='', origin='', destination='', platform='', owner='', state='', ids='', carrier_id: int | None = None, mode='', start='', end=''):
    if start and end and start > end:
        fail('开始日期不能晚于结束日期')
    try:
        start_day = date.fromisoformat(start) if start else None
        end_day = date.fromisoformat(end) if end else None
        wanted = {int(v) for v in ids.split(',') if v} if ids else None
    except ValueError:
        fail('日期或订单编号筛选格式无效')
    result = []
    for o in db.scalars(select(Order).order_by(Order.id.desc())):
        v = order_view(db, o)
        if wanted is not None and o.id not in wanted:
            continue
        if q and q.casefold() not in ' '.join(str(v.get(k, '')) for k in ('number', 'stock_number', 'sku', 'name', 'owner', 'waybills')).casefold():
            continue
        if any(value and v.get(key) != value for key, value in [('source', source), ('sku', sku), ('origin', origin), ('destination', destination), ('platform', platform), ('owner', owner), ('state', state)]):
            continue
        day = dt(o.created_at).astimezone(TZ).date()
        if (start_day and day < start_day) or (end_day and day > end_day):
            continue
        linked = [db.get(Shipment, i) for i in v['shipment_ids']]
        if (carrier_id or mode) and not any((not carrier_id or s.carrier_id == carrier_id) and (not mode or s.data['service']['mode'] == mode) for s in linked):
            continue
        result.append(v)
    groups = {}
    for row in result:
        groups.setdefault((row['source_system'], row['stock_number']), []).append(row)
    for rows in groups.values():
        active = [row for row in rows if row['state'] != '已取消']
        summary = '已取消' if not active else '历史关联待核对' if any(row['legacy_conflict'] for row in active) else logistics_summary([a['state'] for row in active for a in row['allocations']])
        if summary == '全部到仓' and any(row['delivered'] < row['quantity'] for row in active):
            summary = '部分到仓'
        for row in rows:
            row['stock_logistics_state'] = summary
    return result


@app.get('/api/orders')
def orders(q='', source='', sku='', origin='', destination='', platform='', owner='', state='', ids='', carrier_id: int | None = None, mode='', start='', end='', u=Depends(current_user), db=Depends(database)):
    return filtered(db, q, source, sku, origin, destination, platform, owner, state, ids, carrier_id, mode, start, end)


@app.post('/api/orders')
def add_order(body: S.OrderIn, u=Depends(operation), db=Depends(database)):
    return order_view(db, save_order(db, body, u.username))


HEADERS = {'stock_number': '备货单号', 'sku': 'SKU', 'name': '品名', 'quantity': '数量', 'origin': '发货仓', 'destination': '目的仓', 'inbound_number': '入库单号', 'platform': '平台', 'owner': '负责人', 'box_count': '箱数', 'weight': '总毛重kg', 'length': '长cm', 'width': '宽cm', 'height': '高cm', 'notes': '备注'}


def excel_response(wb, filename):
    stream = io.BytesIO()
    wb.save(stream)
    stream.seek(0)
    return StreamingResponse(stream, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', headers={'Content-Disposition': f'attachment; filename="{filename}"'})


@app.get('/api/orders/export')
def export_orders(template: bool = False, q='', source='', sku='', origin='', destination='', platform='', owner='', state='', ids='', carrier_id: int | None = None, mode='', start='', end='', u=Depends(current_user), db=Depends(database)):
    wb = Workbook()
    ws = wb.active
    ws.append(list(HEADERS.values())+([] if template else ['系统单号', '订单来源', '运输状态', '运单号', '已关联数量', '待关联数量', '已到仓数量', '分配状态', '物流轨迹状态']))
    if not template:
        for row in filtered(db, q, source, sku, origin, destination, platform, owner, state, ids, carrier_id, mode, start, end):
            values = [row.get(k) for k in HEADERS]+[row['number'], row['source'], row['state'], '、'.join(row['waybills']), row['allocated'], row['unallocated'], row['delivered'], row['allocation_state'], row['logistics_state']]
            ws.append([("'"+v if v.startswith(('=', '+', '-', '@')) else v) if isinstance(v, str) else v for v in values])
    return excel_response(wb, 'order-template.xlsx' if template else 'sku-orders.xlsx')


@app.post('/api/orders/import')
async def import_orders(file: UploadFile = File(...), u=Depends(operation), db=Depends(database)):
    content = await file.read(5*1024*1024+1)
    if len(content) > 5*1024*1024:
        fail('Excel文件不可超过5MB')
    try:
        # Protect against small zip archives expanding into unbounded XML.
        import zipfile
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            if sum(i.file_size for i in z.infolist()) > 50*1024*1024:
                fail('Excel解压内容过大')
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=False)
        ws = wb.active
        iterator = ws.iter_rows(values_only=True)
        headers = next(iterator)
        if list(headers[:len(HEADERS)]) != list(HEADERS.values()):
            fail('表头不正确，请下载最新模板')
        errors, parsed, seen = [], [], set()
        for line, row in enumerate(iterator, 2):
            if line > 5001:
                fail('单次最多导入5000行')
            if not any(v is not None for v in row):
                continue
            try:
                d = {k: v for k, v in zip(HEADERS, row) if v is not None}
                body = S.OrderIn.model_validate(d)
                key = body.stock_number, body.sku
                if key in seen or db.scalar(select(Order.id).where(Order.source_system == 'manual', Order.stock_number == body.stock_number, Order.sku == body.sku)):
                    raise ValueError('备货单号＋SKU重复')
                seen.add(key)
                parsed.append(body)
            except (ValidationError, ValueError) as exc:
                errors.append({'line': line, 'message': str(exc).split('For further')[0][:500]})
        wb.close()
        if errors:
            return JSONResponse(status_code=422, content={'detail': '整批导入未保存，请修正错误行', 'errors': errors})
        for body in parsed:
            save_order(db, body, u.username)
        return {'created': len(parsed)}
    except HTTPException:
        raise
    except Exception:
        fail('Excel文件无效，请使用提供的xlsx模板')


@app.get('/api/orders/{ident}')
def order_detail(ident: int, u=Depends(current_user), db=Depends(database)):
    o = get(db, Order, ident)
    view = order_view(db, o)
    history_links = db.scalars(select(Allocation).where(Allocation.order_id == ident)).all()
    tracks_by_shipment = {}
    for track in db.scalars(select(Track).where(Track.shipment_id.in_([a.shipment_id for a in history_links]))):
        tracks_by_shipment.setdefault(track.shipment_id, []).append({'id': track.id, **track.data})
    for tracks in tracks_by_shipment.values():
        tracks.sort(key=lambda track: dt(track['time']), reverse=True)
    return {**view, 'shipments': [{**shipment_view(db, db.get(Shipment, a.shipment_id)), 'order_quantity': a.quantity, 'tracks': tracks_by_shipment.get(a.shipment_id, [])} for a in history_links]}


@app.put('/api/orders/{ident}')
def edit_order(ident: int, body: S.OrderIn, u=Depends(operation), db=Depends(database)):
    return order_view(db, save_order(db, body, u.username, existing=get(db, Order, ident)))


@app.post('/api/orders/{ident}/cancel')
def cancel_order(ident: int, body: S.Reason, u=Depends(operation), db=Depends(database)):
    o = get(db, Order, ident)
    if active_allocations(db, order_id=ident):
        fail('订单仍有关联的有效运单，请先取消运输关联')
    o.data = {**o.data, 'cancelled': True}
    audit(db, u.username, '取消订单', f'order:{ident}', after={'reason': body.reason})
    return {'ok': True}


@app.get('/api/shipments')
def shipments(u=Depends(current_user), db=Depends(database)):
    return [shipment_view(db, s) for s in db.scalars(select(Shipment).order_by(Shipment.id.desc()))]


@app.post('/api/shipments')
def add_shipment(body: S.ShipmentIn, u=Depends(operation), db=Depends(database)):
    if not body.waybill:
        fail('请先在承运商下单，取得运单号后再关联商品', 422)
    return shipment_view(db, create_shipment(db, body, u.username))


@app.get('/api/shipments/{ident}')
def shipment_detail(ident: int, u=Depends(current_user), db=Depends(database)):
    return shipment_view(db, get(db, Shipment, ident))


@app.post('/api/shipments/{ident}/allocations')
def add_allocations(ident: int, body: S.AllocationBatch, u=Depends(operation), db=Depends(database)):
    s = get(db, Shipment, ident)
    if not s.waybill:
        fail('历史记录缺少运单号，请先补充运单号再关联商品', 409)
    allocate_orders(db, s, body.allocations, u.username)
    audit(db, u.username, '补充运单商品关联', f'shipment:{ident}', after=body.model_dump())
    return shipment_view(db, s)


class ShipmentPatch(S.Reason):
    waybill: str | None = Field(default=None, max_length=100)
    sub_numbers: list[str] = Field(default_factory=list)
    notes: str = ''


@app.patch('/api/shipments/{ident}')
def edit_shipment(ident: int, body: ShipmentPatch, u=Depends(operation), db=Depends(database)):
    s = get(db, Shipment, ident)
    if s.data.get('cancelled'):
        fail('已取消批次不可修改')
    subs = [v.strip() for v in body.sub_numbers]
    if len(set(subs)) != len(subs) or any(not v for v in subs):
        fail('子单号不可为空或重复')
    existing_tracks = db.scalars(select(Track).where(Track.shipment_id == ident)).all()
    if any(t.data.get('sub_number') and t.data['sub_number'] not in subs for t in existing_tracks):
        fail('有历史轨迹的子单不可移除')
    if s.data.get('actual', {}).get('warehouse') and subs != s.data.get('sub_numbers', []):
        fail('已确认到仓的批次不可变更子单集合，请先更正到仓节点')
    new_waybill = body.waybill.strip() or None if body.waybill else None
    if not new_waybill:
        fail('运单号不能为空，请填写承运商提供的运单号', 422)
    if existing_tracks and new_waybill != s.waybill:
        fail('已有轨迹的运单号不可直接替换，请新建批次或人工处理')
    before = shipment_view(db, s)
    s.waybill = new_waybill
    s.data = {**s.data, 'sub_numbers': subs, 'notes': body.notes}
    refresh_actual(db, s, u.username)
    update_alerts(db)
    audit(db, u.username, '修改运输资料：'+body.reason, f'shipment:{ident}', before, shipment_view(db, s))
    return shipment_view(db, s)


@app.post('/api/shipments/{ident}/cancel')
def cancel_shipment(ident: int, body: S.Reason, u=Depends(operation), db=Depends(database)):
    s = get(db, Shipment, ident)
    if s.data.get('actual', {}).get('departure') and u.role != 'admin':
        fail('已发出的运输批次仅管理员可取消', 403)
    s.data = {**s.data, 'cancelled': True}
    audit(db, u.username, '取消运输批次', f'shipment:{ident}', after={'reason': body.reason})
    update_alerts(db)
    return {'ok': True}


@app.patch('/api/shipments/{ident}/milestones')
def milestones(ident: int, body: S.MilestoneIn, u=Depends(operation), db=Depends(database)):
    s = get(db, Shipment, ident)
    if s.data.get('cancelled'):
        fail('已取消批次不可修改')
    milestone(db, s, body, u.username)
    update_alerts(db)
    return shipment_view(db, s)


@app.get('/api/shipments/{ident}/tracks')
def tracks(ident: int, u=Depends(current_user), db=Depends(database)):
    get(db, Shipment, ident)
    return sorted([{'id': t.id, **t.data} for t in db.scalars(select(Track).where(Track.shipment_id == ident))], key=lambda t: dt(t['time']), reverse=True)


@app.post('/api/shipments/{ident}/tracks')
def create_track(ident: int, body: S.TrackIn, u=Depends(operation), db=Depends(database)):
    s = get(db, Shipment, ident)
    if s.data.get('cancelled'):
        fail('已取消批次不可录入轨迹')
    if dt(body.time) > datetime.now(timezone.utc)+timedelta(minutes=5):
        fail('轨迹发生时间不可晚于当前时间')
    t = add_track(db, s, body, u.username)
    update_alerts(db)
    return {'id': t.id, **t.data}


class NodePatch(S.Reason):
    node: S.Node | None


@app.patch('/api/tracks/{ident}')
def confirm_track(ident: int, body: NodePatch, u=Depends(operation), db=Depends(database)):
    t = get(db, Track, ident)
    s = get(db, Shipment, t.shipment_id)
    if s.data.get('cancelled'):
        fail('已取消批次不可调整轨迹')
    before = t.data
    t.data = {**t.data, 'node': body.node, 'manual_node': True}
    audit(db, u.username, '人工确认轨迹：'+body.reason, f'track:{ident}', before, t.data)
    refresh_actual(db, s, u.username)
    update_alerts(db)
    return {'ok': True}


@app.get('/api/node-rules')
def rules(u=Depends(current_user), db=Depends(database)):
    return [{'id': r.id, **r.data} for r in db.scalars(select(Rule))]


@app.post('/api/node-rules')
def create_rule(body: S.RuleIn, u=Depends(operation), db=Depends(database)):
    d = body.model_dump()
    validate_rule(d)
    if body.carrier_id:
        get(db, Carrier, body.carrier_id)
    r = Rule(data=d)
    db.add(r)
    db.flush()
    audit(db, u.username, '创建节点规则', f'rule:{r.id}', after=d)
    return {'id': r.id}


@app.put('/api/node-rules/{ident}')
def update_rule(ident: int, body: S.RuleIn, u=Depends(operation), db=Depends(database)):
    validate_rule(body.model_dump())
    if body.carrier_id:
        get(db, Carrier, body.carrier_id)
    r = get(db, Rule, ident)
    audit(db, u.username, '修改节点规则', f'rule:{ident}', r.data, body.model_dump())
    r.data = body.model_dump()
    return {'id': ident}


class RuleTest(BaseModel):
    rule: S.RuleIn
    text: str = Field(max_length=3000)


@app.post('/api/node-rules/test')
def test_rule(body: RuleTest, u=Depends(operation)):
    import re
    d = body.rule.model_dump()
    validate_rule(d)
    def match(p):
        return bool(re.search(p, body.text, re.I)) if d['regex'] else any(x.strip().casefold() in body.text.casefold() for x in p.split('|') if x.strip())
    matched = bool(d['active'] and match(d['pattern']) and not (d['exclude'] and match(d['exclude'])))
    return {'matched': matched, 'node': d['node'] if matched else None}


class Reprocess(BaseModel):
    apply: bool = False
    preview_hash: str = ''


@app.post('/api/shipments/{ident}/reprocess')
def reprocess(ident: int, body: Reprocess, u=Depends(operation), db=Depends(database)):
    s = get(db, Shipment, ident)
    if s.data.get('cancelled'):
        fail('已取消批次不可重算')
    diffs = []
    for t in db.scalars(select(Track).where(Track.shipment_id == ident)):
        if t.data.get('manual_node'):
            continue
        r = matching_rule(db, t.data['text'], s.carrier_id)
        node = r.data['node'] if r else None
        if node != t.data.get('node'):
            diffs.append({'id': t.id, 'text': t.data['text'], 'before': t.data.get('node'), 'after': node})
    import json
    digest = hashlib.sha256(json.dumps({'diffs': diffs, 'actual': s.data.get('actual'), 'manual': s.data.get('manual_actual')}, sort_keys=True).encode()).hexdigest()
    if body.apply:
        if body.preview_hash != digest:
            fail('规则或节点已有变化，请重新预览后应用', 409)
        for diff in diffs:
            t = db.get(Track, diff['id'])
            t.data = {**t.data, 'node': diff['after']}
        db.flush()
        refresh_actual(db, s, u.username)
        update_alerts(db)
        audit(db, u.username, '应用节点重算', f'shipment:{ident}', after={'diffs': diffs})
    return {'diffs': diffs, 'preview_hash': digest, 'applied': body.apply}


@app.get('/api/dashboard')
def dashboard(start='', end='', carrier_id: int | None = None, platform='', mode='', origin='', destination='', u=Depends(current_user), db=Depends(database)):
    rows = [o for o in filtered(db, start=start, end=end, carrier_id=carrier_id, platform=platform, mode=mode, origin=origin, destination=destination) if o['state'] != '已取消']
    ids = {o['id'] for o in rows}
    alerts, missing = update_alerts(db)
    def batch_matches(ident):
        s = db.get(Shipment, ident)
        return (not carrier_id or s.carrier_id == carrier_id) and (not mode or s.data['service']['mode'] == mode)
    alerts = [{**a, 'order_ids': [i for i in a['order_ids'] if i in ids]} for a in alerts if ids.intersection(a['order_ids']) and batch_matches(a['shipment_id'])]
    missing = [{**a, 'order_ids': [i for i in a['order_ids'] if i in ids]} for a in missing if ids.intersection(a['order_ids']) and batch_matches(a['shipment_id'])]
    today = datetime.now(TZ).date()
    trend = [{'day': (today-timedelta(days=i)).isoformat(), 'count': sum(dt(o['created_at']).astimezone(TZ).date() == today-timedelta(days=i) for o in rows)} for i in reversed(range(14))]
    return {'total': len(rows), 'in_transit': sum(o['state'] == '运输中' for o in rows), 'overdue': len({i for a in alerts if a['state'] == 'overdue' for i in a['order_ids']}), 'completed': sum(o['state'] == '全部到仓' for o in rows), 'quantity': sum(o['quantity'] for o in rows), 'weight': sum(o['weight'] for o in rows) if all(o.get('weight') is not None for o in rows) else None, 'volume': round(sum(o['volume'] for o in rows), 6) if all(o['volume'] is not None for o in rows) else None, 'states': [{'state': s, 'count': sum(o['state'] == s for o in rows)} for s in STATES[:-1]], 'trend': trend, 'alerts': alerts, 'missing': missing}


@app.get('/api/alerts')
def alerts(u=Depends(current_user), db=Depends(database)):
    a, m = update_alerts(db)
    return {'alerts': a, 'missing': m}


@app.get('/api/integrations')
def integrations(u=Depends(operation), db=Depends(database)):
    worker = db.get(Setting, 'worker')
    return {'providers': configuration(), 'feishu_configured': all(os.getenv(k) for k in ('FEISHU_APP_ID', 'FEISHU_APP_SECRET', 'FEISHU_REDIRECT_URI')), 'worker_heartbeat': worker.data['heartbeat'] if worker else None, 'lingxing_note': '通过已授权的MCP/API网关接入；网关字段映射见docs/INTEGRATIONS.md'}


@app.post('/api/sync-jobs')
def create_job(body: S.JobIn, u=Depends(operation), db=Depends(database)):
    if (body.provider == 'lingxing') != (body.kind == 'orders'):
        fail('提供方与同步类型不匹配')
    for ident in body.shipment_ids:
        s = get(db, Shipment, ident)
        if db.get(Carrier, s.carrier_id).data['provider'] != body.provider:
            fail('选择的批次与接口提供方不一致')
    job = enqueue(db, body.provider, body.kind, body.shipment_ids, u.username)
    return {'id': job.id, 'status': job.status}


@app.get('/api/sync-jobs')
def jobs(u=Depends(operation), db=Depends(database)):
    return [{'id': j.id, 'provider': j.provider, 'kind': j.kind, 'status': j.status, 'created_at': j.created_at, 'updated_at': j.updated_at, **j.data} for j in db.scalars(select(SyncJob).order_by(SyncJob.id.desc()).limit(200))]


@app.get('/api/sync-jobs/{ident}')
def job_detail(ident: int, u=Depends(operation), db=Depends(database)):
    j = get(db, SyncJob, ident)
    return {'id': j.id, 'status': j.status, 'updated_at': j.updated_at, **j.data}


@app.get('/api/raw-records')
def raw_records(u=Depends(operation), db=Depends(database)):
    return [{'id': r.id, 'provider': r.provider, 'external_id': r.external_id, 'status': r.status, 'synced_at': r.synced_at, 'issues': r.data.get('issues', [])} for r in db.scalars(select(RawRecord).where(RawRecord.provider == 'lingxing').order_by(RawRecord.id.desc()))]


@app.get('/api/raw-records/{ident}')
def raw_detail(ident: int, u=Depends(operation), db=Depends(database)):
    r = get(db, RawRecord, ident)
    if r.provider != 'lingxing':
        fail('仅允许查看备货单原始业务资料', 403)
    return {'id': r.id, 'status': r.status, **r.data}


class StockPayload(BaseModel):
    stock: dict


@app.post('/api/raw-records/import')
def import_stock(body: StockPayload, u=Depends(operation), db=Depends(database)):
    audit(db, u.username, '导入ERP备货单资料', 'lingxing', after={'stock_number': body.stock.get('stock_number')})
    return upsert_stock(db, body.stock, u.username)


@app.post('/api/raw-records/{ident}/resolve')
def resolve_stock(ident: int, body: StockPayload, u=Depends(operation), db=Depends(database)):
    raw = get(db, RawRecord, ident)
    if raw.provider != 'lingxing' or body.stock.get('stock_number') != raw.external_id:
        fail('不能更改原始记录的备货单号')
    original = copy.deepcopy(raw.data)
    result = upsert_stock(db, body.stock, u.username)
    raw.data = {**raw.data, 'original_response': original.get('original_response', original.get('response')), 'resolved_by': u.username}
    audit(db, u.username, '补全ERP备货单', f'raw:{ident}', {'issues': original.get('issues')}, {'issues': raw.data.get('issues')})
    return result


@app.get('/api/waybill-matches')
def matches(u=Depends(operation), db=Depends(database)):
    from .business_config import service_suggestions
    return [{'id': m.id, 'provider': m.provider, 'waybill': m.waybill, 'stock_number': m.stock_number, 'sku': m.sku, 'quantity': m.data.get('quantity'), 'status': m.status, 'service_matches': service_suggestions(db, m.provider, m.data.get('raw', {})), 'candidate_order_ids': m.data.get('candidate_order_ids', []), 'shipment_id': m.data.get('shipment_id'), 'reference': {k: m.data.get('raw', {}).get(k) for k in ('customernumber1', 'customernumber2', 'client_reference', 'totalname')}} for m in db.scalars(select(WaybillMatch).order_by(WaybillMatch.id.desc()))]


@app.post('/api/raw-records/{ident}/acknowledge')
def acknowledge_raw(ident: int, body: S.Reason, u=Depends(operation), db=Depends(database)):
    import json
    r = get(db, RawRecord, ident)
    if r.provider != 'lingxing' or r.status != 'pending':
        fail('仅能确认待处理备货单记录')
    digest = hashlib.sha256(json.dumps(r.data['response'], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    r.data = {**r.data, 'acknowledged_hash': digest, 'acknowledged_by': u.username, 'acknowledged_reason': body.reason, 'acknowledged_at': now()}
    r.status = 'acknowledged'
    audit(db, u.username, '确认异常并保留当前业务数据', f'raw:{ident}', after={'reason': body.reason})
    return {'ok': True, 'status': r.status}


class MatchIn(S.ShipmentIn):
    reason: str = Field(min_length=1)


@app.post('/api/waybill-matches/{ident}/confirm')
def confirm_match(ident: int, body: MatchIn, u=Depends(operation), db=Depends(database)):
    m = get(db, WaybillMatch, ident)
    if m.status == 'confirmed':
        fail('该匹配已确认，请在运输批次处理后续调整', 409)
    if body.waybill != m.waybill or get(db, Carrier, body.carrier_id).data['provider'] != m.provider:
        fail('运单号或承运商与待关联记录不一致')
    payload = S.ShipmentIn.model_validate(body.model_dump(exclude={'reason'}))
    if payload.allocations is None:
        fail('确认承运商运单时必须明确填写每个商品的本次运输数量')
    if m.stock_number and m.sku:
        ids = payload.order_ids if payload.order_ids is not None else [a.order_id for a in payload.allocations]
        if any((get(db, Order, i).stock_number, get(db, Order, i).sku) != (m.stock_number, m.sku) for i in ids):
            fail('所选商品与承运商备货单及SKU不一致')
        known_quantity = m.data.get('quantity')
        supplied = sum(a.quantity for a in payload.allocations) if payload.allocations is not None else sum(get(db, Order, i).quantity for i in ids)
        if known_quantity is not None and supplied != known_quantity:
            fail('本次运输数量与承运商提供的商品数量不一致')
    existing = db.scalar(select(Shipment).where(Shipment.carrier_id == body.carrier_id, Shipment.waybill == body.waybill).with_for_update())
    if existing:
        items = payload.allocations if payload.allocations is not None else [S.AllocationIn(order_id=i, quantity=get(db, Order, i).quantity) for i in payload.order_ids]
        allocate_orders(db, existing, items, u.username)
        s = existing
    else:
        s = create_shipment(db, payload, u.username)
    m.status, m.data = 'confirmed', {**m.data, 'shipment_id': s.id}
    audit(db, u.username, '确认运单关联：'+body.reason, f'match:{ident}', after={'shipment_id': s.id})
    return {'shipment_id': s.id}


@app.get('/api/settings')
def settings(u=Depends(current_user), db=Depends(database)):
    v = db.get(Setting, 'alerts')
    return v.data if v else {'overdue_days': 0}


class AlertSetting(S.CleanModel):
    overdue_days: float = Field(ge=0, le=720, allow_inf_nan=False)


@app.put('/api/settings')
def set_settings(body: AlertSetting, u=Depends(admin), db=Depends(database)):
    v = db.get(Setting, 'alerts')
    if v:
        audit(db, u.username, '修改预警阈值', 'settings', v.data, body.model_dump())
        v.data = body.model_dump()
    else:
        db.add(Setting(key='alerts', data=body.model_dump()))
        audit(db, u.username, '设置预警阈值', 'settings', after=body.model_dump())
    update_alerts(db)
    return body


@app.get('/api/audit-logs')
def logs(u=Depends(admin), db=Depends(database)):
    return [{'id': a.id, 'user': a.user, 'action': a.action, 'entity': a.entity, 'created_at': a.created_at, **a.data} for a in db.scalars(select(Audit).order_by(Audit.id.desc()).limit(300))]


@app.get('/api/expenses')
def expenses(u=Depends(finance)):
    return {'items': [], 'read_only': True, 'fields': ['系统单号', '运单号', '金额', '币种', '费用日期', '付款状态', '付款日期', '付款流水号', '备注'], 'note': '首期仅预留字段展示，未接入财务数据，无录入或付款操作'}


dist = Path(__file__).resolve().parents[2] / 'frontend' / 'dist'
if (dist/'assets').exists():
    app.mount('/assets', StaticFiles(directory=dist/'assets'), name='assets')


@app.get('/{path:path}', include_in_schema=False)
def spa(path: str):
    if path.startswith('api/'):
        fail('接口不存在', 404)
    if not (dist/'index.html').exists():
        fail('前端尚未构建，请运行start.ps1或npm run build', 503)
    return FileResponse(dist/'index.html')
