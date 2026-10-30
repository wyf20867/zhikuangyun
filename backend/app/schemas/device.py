"""设备运维 Schema"""
from datetime import date, datetime
from decimal import Decimal
from pydantic import BaseModel


class DeviceMetricReport(BaseModel):
    """健康度重算请求（健康度与状态由服务侧按天衰减维护，不接受上报值）"""
    device_id: int


class DeviceOut(BaseModel):
    id: int
    mine_id: int
    device_code: str
    device_name: str
    device_type: str
    health_score: Decimal | None = None
    status: int
    install_date: date | None = None
    created_at: datetime


class DeviceHealthOut(BaseModel):
    id: int
    device_code: str
    device_name: str
    health_score: Decimal | None = None
    status: int
    advice: str | None = None


class DeviceCreate(BaseModel):
    """新设备以满健康度 100% 入库，后续由健康度引擎按天衰减"""
    mine_id: int
    device_code: str
    device_name: str
    device_type: str
    install_date: date | None = None


class DeviceUpdate(BaseModel):
    """健康度与状态由健康度引擎按天自动维护，不开放编辑"""
    mine_id: int | None = None
    device_code: str | None = None
    device_name: str | None = None
    device_type: str | None = None
    install_date: date | None = None
