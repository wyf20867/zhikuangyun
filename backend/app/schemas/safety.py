"""安全监测 Schema"""
from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel


class SafetyReportRequest(BaseModel):
    mine_id: int
    zone_code: str
    metric_type: str
    metric_value: Decimal
    unit: str | None = None
    collect_time: datetime


class SafetyMetricOut(BaseModel):
    id: int
    mine_id: int
    zone_code: str
    metric_type: str
    metric_value: Decimal
    unit: str | None = None
    collect_time: datetime


class AlertOut(BaseModel):
    id: int
    mine_id: int
    alert_type: str
    level: int
    content: str | None = None
    status: int
    handler_id: int | None = None
    alert_time: datetime | None = None
    created_at: datetime


class AlertHandleRequest(BaseModel):
    status: int = 1
    handler_id: int | None = None


class SafetyMetricCreate(BaseModel):
    mine_id: int
    zone_code: str
    metric_type: str
    metric_value: Decimal
    unit: str | None = None
    collect_time: datetime | None = None


class SafetyMetricUpdate(BaseModel):
    zone_code: str | None = None
    metric_type: str | None = None
    metric_value: Decimal | None = None
    unit: str | None = None
    collect_time: datetime | None = None


class AlertCreate(BaseModel):
    mine_id: int
    alert_type: str
    level: int = 1
    content: str | None = None
    zone_code: str | None = None


class AlertUpdate(BaseModel):
    alert_type: str | None = None
    level: int | None = None
    content: str | None = None
    status: int | None = None
    zone_code: str | None = None
