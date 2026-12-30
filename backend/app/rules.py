import copy
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from .db import Rule, Track
from .domain import fail, dt, utc, audit, recompute_estimates, NODES

def validate_rule(data):
    if data["regex"]:
        # Restricted syntax avoids nested/ambiguous repetition and catastrophic backtracking.
        for pattern in [data["pattern"], data["exclude"]]:
            if len(pattern) > 300 or re.search(r"[()*+{}\\]", pattern):
                fail(
                    "正则仅支持字符类、锚点、可选字符和分支；重复量词、分组及反斜线不允许"
                )
            try:
                re.compile(pattern)
            except re.error:
                fail("正则表达式无效")

def matching_rule(db, text, carrier_id):
    rules = sorted(
        db.scalars(select(Rule)).all(),
        key=lambda r: (
            -r.data["priority"],
            -(r.data.get("carrier_id") is not None),
            r.id,
        ),
    )
    for rule in rules:
        d = rule.data
        if not d["active"] or d.get("carrier_id") not in (None, carrier_id):
            continue
        match = lambda p: (
            bool(re.search(p, text, re.IGNORECASE))
            if d["regex"]
            else any(
                word.strip().casefold() in text.casefold()
                for word in p.split("|")
                if word.strip()
            )
        )
        if match(d["pattern"]) and not (d["exclude"] and match(d["exclude"])):
            return rule
    return None

def refresh_actual(db, s, actor="worker"):
    before = copy.deepcopy(s.data)
    data = copy.deepcopy(s.data)
    tracks = db.scalars(select(Track).where(Track.shipment_id == s.id)).all()
    manual = data.get("manual_actual", [])
    for node in NODES:
        if node in manual:
            continue
        main = [
            t.data["time"]
            for t in tracks
            if t.data.get("node") == node and not t.data.get("sub_number")
        ]
        candidates = main[:]
        if node == "warehouse":
            subs = data.get("sub_numbers", [])
            times = []
            for sub in subs:
                matches = [
                    t.data["time"]
                    for t in tracks
                    if t.data.get("node") == node and t.data.get("sub_number") == sub
                ]
                if matches:
                    times.append(min(matches, key=dt))
            if subs and len(times) == len(subs):
                candidates.append(max(times, key=dt))
        else:
            candidates += [
                t.data["time"]
                for t in tracks
                if t.data.get("node") == node
                and t.data.get("sub_number") in data.get("sub_numbers", [])
            ]
        if candidates:
            data["actual"][node] = min(candidates, key=dt)
        else:
            data["actual"].pop(node, None)
    s.data = recompute_estimates(data)
    if before != s.data:
        audit(db, actor, "更新运输节点", f"shipment:{s.id}", before, s.data)

def add_track(db, s, body, actor, source="manual"):
    data = body.model_dump()
    data["time"] = utc(data["time"])
    if data["sub_number"] and data["sub_number"] not in s.data.get("sub_numbers", []):
        fail("子单号未登记在该运输批次")
    fingerprint = hashlib.sha256(
        json.dumps(
            [s.id, data["time"], data["text"], data["location"], data["sub_number"]],
            ensure_ascii=False,
        ).encode()
    ).hexdigest()
    existing = db.scalar(select(Track).where(Track.fingerprint == fingerprint))
    if existing:
        return existing
    rule = matching_rule(db, data["text"], s.carrier_id)
    data.update(
        source=source,
        manual_node=bool(data.get("node")),
        node=data.get("node") or (rule.data["node"] if rule else None),
    )
    t = Track(shipment_id=s.id, fingerprint=fingerprint, data=data)
    db.add(t)
    db.flush()
    audit(db, actor, "录入轨迹", f"track:{t.id}", after=data)
    refresh_actual(db, s, actor)
    return t

def milestone(db, s, body, actor):
    before = copy.deepcopy(s.data)
    data = copy.deepcopy(s.data)
    if body.node == "received" and body.kind == "estimated":
        fail("收货节点不设置预计时间")
    if body.time:
        value = utc(body.time)
        if body.kind == "actual" and dt(value) > datetime.now(timezone.utc) + timedelta(
            minutes=5
        ):
            fail("实际节点时间不可晚于当前时间")
        data[body.kind][body.node] = value
    else:
        data[body.kind].pop(body.node, None)
    if body.kind == "estimated":
        data["locks"][body.node] = body.locked
    else:
        data["manual_actual"] = sorted(set(data.get("manual_actual", []) + [body.node]))
        ordered = [(n, dt(data["actual"][n])) for n in NODES if data["actual"].get(n)]
        if any(a[1] > b[1] for a, b in zip(ordered, ordered[1:])):
            fail("实际节点时间必须符合收货、发出、到港、清关、到仓顺序")
    s.data = recompute_estimates(data)
    audit(db, actor, "人工调整节点：" + body.reason, f"shipment:{s.id}", before, s.data)
