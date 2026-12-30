from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator, ConfigDict

Node = Literal['received', 'departure', 'arrival', 'clearance', 'warehouse']
Provider = Literal['lingxing', 'czgj', 'huoxing']


class CleanModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')


class OrderIn(CleanModel):
    stock_number: str = Field(min_length=1, max_length=100)
    sku: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    quantity: int = Field(gt=0, le=100000000)
    origin: str = Field(min_length=1, max_length=100)
    destination: str = Field(min_length=1, max_length=100)
    inbound_number: str = ''
    platform: Literal['', 'Amazon', 'TikTok', 'Shopify', '美多客'] = ''
    owner: str = ''
    notes: str = ''
    box_count: int = Field(default=0, ge=0)
    weight: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    length: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    width: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    height: float | None = Field(default=None, gt=0, allow_inf_nan=False)


class ServiceIn(CleanModel):
    name: str = ''
    region: str = Field(default='', max_length=100)
    mode: str = Field(default='普船', min_length=1, max_length=100)
    carrier_service: str = Field(default='', max_length=200)
    customs: str = Field(default='双清包税', min_length=1)
    departure_days: float = Field(default=1, gt=0, allow_inf_nan=False)
    transit_days: float = Field(default=15, gt=0, allow_inf_nan=False)
    clearance_days: float = Field(default=2, gt=0, allow_inf_nan=False)
    delivery_days: float = Field(default=3, gt=0, allow_inf_nan=False)

    @model_validator(mode='after')
    def service_label(self):
        self.name = ' · '.join(v for v in (self.region, self.mode, self.customs) if v)
        return self


class CarrierIn(CleanModel):
    code: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1)
    provider: Literal['manual', 'czgj', 'huoxing'] = 'manual'
    contact: str = ''
    phone: str = ''
    notes: str = ''
    active: bool = True
    services: list[ServiceIn] = Field(default_factory=list)

    @model_validator(mode='after')
    def unique_services(self):
        if len({(s.region, s.mode, s.customs) for s in self.services}) != len(self.services):
            raise ValueError('同一承运商的国家地区、物流方式和清关方式组合不可重复')
        return self


class AllocationIn(CleanModel):
    order_id: int = Field(gt=0)
    quantity: int = Field(gt=0, strict=True, le=100000000)


class AllocationBatch(CleanModel):
    allocations: list[AllocationIn] = Field(min_length=1, max_length=200)

    @model_validator(mode='after')
    def unique_orders(self):
        if len({a.order_id for a in self.allocations}) != len(self.allocations):
            raise ValueError('同一运单的商品明细不可重复')
        return self


class ShipmentIn(CleanModel):
    carrier_id: int
    service_name: str
    waybill: str | None = Field(default=None, max_length=100)
    order_ids: list[int] | None = Field(default=None, min_length=1, max_length=200)
    allocations: list[AllocationIn] | None = Field(default=None, min_length=1, max_length=200)
    planned_handover: str
    sub_numbers: list[str] = Field(default_factory=list)
    notes: str = ''

    @field_validator('waybill')
    @classmethod
    def blank(cls, v):
        return v or None

    @model_validator(mode='after')
    def unique(self):
        if (self.order_ids is None) == (self.allocations is None):
            raise ValueError('请选择商品及运输数量；旧接口order_ids与allocations不可同时提交')
        ids = self.order_ids if self.order_ids is not None else [a.order_id for a in self.allocations]
        if len(set(ids)) != len(ids) or any(i <= 0 for i in ids):
            raise ValueError('批次中的订单不可重复')
        if len(set(self.sub_numbers)) != len(self.sub_numbers) or any(not v.strip() for v in self.sub_numbers):
            raise ValueError('子单号不可重复或为空')
        return self


class RuleIn(CleanModel):
    name: str = Field(min_length=1)
    carrier_id: int | None = None
    node: Node
    pattern: str = Field(min_length=1, max_length=300)
    exclude: str = Field(default='', max_length=300)
    regex: bool = False
    priority: int = 100
    active: bool = True


class TrackIn(CleanModel):
    time: str
    text: str = Field(min_length=1, max_length=3000)
    location: str = ''
    sub_number: str = ''
    node: Node | None = None


class MilestoneIn(CleanModel):
    node: Node
    kind: Literal['estimated', 'actual']
    time: str | None = None
    locked: bool = True
    reason: str = Field(min_length=1)


class UserIn(CleanModel):
    username: str = Field(min_length=2, max_length=80)
    name: str = Field(min_length=1)
    password: str = Field(min_length=12, max_length=128)
    role: Literal['admin', 'operator', 'finance', 'viewer']


class JobIn(CleanModel):
    provider: Provider
    kind: Literal['orders', 'waybills', 'tracks']
    shipment_ids: list[int] = Field(default_factory=list, max_length=200)


class Reason(CleanModel):
    reason: str = Field(min_length=1, max_length=500)
