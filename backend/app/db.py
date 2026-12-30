import os
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy import create_engine, String, JSON, ForeignKey, UniqueConstraint, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def now():
    return datetime.now(timezone.utc).isoformat()


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = 'users'
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(30))
    active: Mapped[bool] = mapped_column(default=True)
    feishu_id: Mapped[str | None] = mapped_column(String(200), unique=True, nullable=True)


class SessionToken(Base):
    __tablename__ = 'sessions'
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id'))
    expires: Mapped[str] = mapped_column(String(40))


class Carrier(Base):
    __tablename__ = 'carriers'
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(80), unique=True)
    data: Mapped[dict] = mapped_column(JSON)


class Order(Base):
    __tablename__ = 'orders'
    __table_args__ = (UniqueConstraint('source_system', 'stock_number', 'sku'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(30), unique=True)
    source_system: Mapped[str] = mapped_column(String(30))
    stock_number: Mapped[str] = mapped_column(String(100), index=True)
    sku: Mapped[str] = mapped_column(String(100), index=True)
    quantity: Mapped[int]
    data: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class DailySequence(Base):
    __tablename__ = 'daily_sequences'
    day: Mapped[str] = mapped_column(String(8), primary_key=True)
    value: Mapped[int]


class Shipment(Base):
    __tablename__ = 'shipments'
    __table_args__ = (UniqueConstraint('carrier_id', 'waybill'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(40), unique=True)
    carrier_id: Mapped[int] = mapped_column(ForeignKey('carriers.id'))
    waybill: Mapped[str | None] = mapped_column(String(100), nullable=True)
    data: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Allocation(Base):
    __tablename__ = 'allocations'
    __table_args__ = (UniqueConstraint('shipment_id', 'order_id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey('shipments.id'), index=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('orders.id'), index=True)
    quantity: Mapped[int]


class Track(Base):
    __tablename__ = 'tracks'
    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey('shipments.id'), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True)
    data: Mapped[dict] = mapped_column(JSON)


class Rule(Base):
    __tablename__ = 'rules'
    id: Mapped[int] = mapped_column(primary_key=True)
    data: Mapped[dict] = mapped_column(JSON)


class Alert(Base):
    __tablename__ = 'alerts'
    __table_args__ = (UniqueConstraint('shipment_id', 'node'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    shipment_id: Mapped[int] = mapped_column(ForeignKey('shipments.id'))
    node: Mapped[str] = mapped_column(String(30))
    data: Mapped[dict] = mapped_column(JSON)


class Setting(Base):
    __tablename__ = 'settings'
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON)


class Audit(Base):
    __tablename__ = 'audit_logs'
    id: Mapped[int] = mapped_column(primary_key=True)
    user: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(200))
    entity: Mapped[str] = mapped_column(String(100))
    data: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class RawRecord(Base):
    __tablename__ = 'raw_records'
    __table_args__ = (UniqueConstraint('provider', 'external_id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(30))
    external_id: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(30), default='pending')
    data: Mapped[dict] = mapped_column(JSON)
    synced_at: Mapped[str] = mapped_column(String(40), default=now)


class SyncJob(Base):
    __tablename__ = 'sync_jobs'
    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(30))
    kind: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(30), default='queued')
    active_key: Mapped[str | None] = mapped_column(String(100), unique=True, nullable=True)
    data: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class WaybillMatch(Base):
    __tablename__ = 'waybill_matches'
    __table_args__ = (UniqueConstraint('provider', 'waybill', 'stock_number', 'sku'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(String(30))
    waybill: Mapped[str] = mapped_column(String(100))
    stock_number: Mapped[str] = mapped_column(String(100))
    sku: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(30), default='pending')
    data: Mapped[dict] = mapped_column(JSON)


db_path = Path(__file__).resolve().parents[2] / 'crossborder.db'
engine = create_engine(os.getenv('CROSSBORDER_DATABASE_URL', f'sqlite:///{db_path.as_posix()}'), **({'connect_args': {'check_same_thread': False}} if os.getenv('CROSSBORDER_DATABASE_URL', 'sqlite:').startswith('sqlite:') else {}))
if engine.dialect.name == 'sqlite':
    @event.listens_for(engine, 'connect')
    def configure(conn, _):
        conn.execute('PRAGMA foreign_keys=ON')
        conn.execute('PRAGMA busy_timeout=15000')

SessionLocal = sessionmaker(engine, expire_on_commit=False)
