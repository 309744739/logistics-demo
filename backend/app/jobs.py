import time
import logging
import hashlib
import json
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import select, update, or_, and_
from sqlalchemy.exc import IntegrityError
from .db import SyncJob, SessionLocal, Shipment, Carrier, Setting, now
from .domain import dt, shipment_state, update_alerts, audit, get
from .integrations import sync_tracks, sync_lingxing, sync_waybills, configuration


def enqueue(db, provider, kind, shipment_ids, actor):
    key = provider+':'+kind+':'+hashlib.sha256(json.dumps(sorted(set(shipment_ids))).encode()).hexdigest()[:16]
    existing = db.scalar(select(SyncJob).where(SyncJob.active_key == key))
    if existing:
        return existing
    try:
        with db.begin_nested():
            job = SyncJob(provider=provider, kind=kind, active_key=key, data={'shipment_ids': sorted(set(shipment_ids)), 'actor': actor})
            db.add(job)
            db.flush()
            audit(db, actor, '创建同步任务', f'job:{job.id}', after={'provider': provider, 'kind': kind})
        return job
    except IntegrityError:
        return db.scalar(select(SyncJob).where(SyncJob.active_key == key))


def execute_one():
    cutoff = (datetime.now(timezone.utc)-timedelta(minutes=15)).isoformat()
    eligible = or_(SyncJob.status == 'queued', and_(SyncJob.status == 'running', SyncJob.updated_at < cutoff))
    with SessionLocal() as db:
        job = db.scalar(select(SyncJob).where(eligible).order_by(SyncJob.id).with_for_update(skip_locked=True))
        if not job:
            return False
        ident = job.id
        claim = db.execute(update(SyncJob).where(SyncJob.id == ident, eligible).values(status='running', updated_at=now()))
        if claim.rowcount != 1:
            return False
        db.commit()
    # Keep the job row locked for the complete execution; stale recovery cannot run concurrently.
    with SessionLocal() as db:
        job = db.scalar(select(SyncJob).where(SyncJob.id == ident).with_for_update())
        if job.status != 'running':
            return True
        result, error = {}, None
        try:
            with db.begin_nested():
                actor = job.data['actor']
                if job.kind == 'orders':
                    result = {'records': sync_lingxing(db, actor)}
                elif job.kind == 'waybills':
                    result = {'records': sync_waybills(db, job.provider)}
                else:
                    ids = job.data.get('shipment_ids', [])
                    shipments = db.scalars(select(Shipment).join(Carrier).where(Carrier.data['provider'].as_string() == job.provider).order_by(Shipment.id).with_for_update()).all()
                    outcomes = []
                    for shipment in shipments:
                        if ids and shipment.id not in ids:
                            continue
                        if shipment_state(shipment) in ('全部到仓', '已取消'):
                            continue
                        try:
                            with db.begin_nested():
                                count = sync_tracks(db, shipment, actor)
                            outcomes.append({'shipment_id': shipment.id, 'ok': True, 'events': count})
                        except Exception as exc:
                            message = exc.detail if isinstance(exc, HTTPException) else '接口通信或响应解析失败，请检查配置与第三方服务'
                            shipment.data = {**shipment.data, 'last_attempt': now(), 'sync_error': message}
                            outcomes.append({'shipment_id': shipment.id, 'ok': False, 'message': message})
                    result = {'shipments': outcomes}
                update_alerts(db)
        except Exception as exc:
            error = exc.detail if isinstance(exc, HTTPException) else '同步失败：接口响应格式或数据校验异常，请检查接入配置'
        failed = sum(not r['ok'] for r in result.get('shipments', []))
        job.status = 'failed' if error or (failed and failed == len(result['shipments'])) else 'partial' if failed else 'succeeded'
        job.data = {**job.data, 'result': result, 'error': error}
        job.active_key, job.updated_at = None, now()
        audit(db, job.data['actor'], '同步任务结束', f'job:{job.id}', after={'status': job.status, 'error': error})
        db.commit()
    return True


def schedule():
    with SessionLocal() as db:
        # Serialize scheduler ticks on PostgreSQL. SQLite is supported with one worker.
        if db.bind.dialect.name == 'postgresql':
            from sqlalchemy import text
            db.execute(text('SELECT pg_advisory_xact_lock(8619443)'))
        tick = db.get(Setting, 'scheduler')
        due = not tick or (datetime.now(timezone.utc)-dt(tick.data['last_tick'])).total_seconds() >= 1800
        if due:
            for item in configuration():
                if not item['configured']:
                    continue
                p = item['provider']
                enqueue(db, p, 'orders' if p == 'lingxing' else 'waybills', [], 'worker')
                if p != 'lingxing':
                    enqueue(db, p, 'tracks', [], 'worker')
            if not tick:
                db.add(Setting(key='scheduler', data={'last_tick': now()}))
            else:
                tick.data = {'last_tick': now()}
        update_alerts(db)
        heartbeat = db.get(Setting, 'worker')
        if heartbeat:
            heartbeat.data = {'heartbeat': now()}
        else:
            db.add(Setting(key='worker', data={'heartbeat': now()}))
        db.commit()


def run():
    logging.basicConfig(level=logging.INFO)
    with SessionLocal() as db:
        from .upgrade import upgrade_days
        upgrade_days(db)
        db.commit()
    while True:
        try:
            schedule()
            while execute_one():
                pass
        except Exception:
            logging.exception('Worker cycle failed')
        time.sleep(60)


if __name__ == '__main__':
    run()
