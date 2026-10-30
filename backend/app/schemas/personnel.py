"""人员定位 Schema"""
from datetime import datetime
from decimal import Decimal
from pydantic import BaseModel


class CheckinRequest(BaseModel):
    worker_id: int
    zone_code: str
    pos_x: float | None = None
    pos_y: float | None = None
    pos_z: float | None = None


class PersonnelPositionOut(BaseModel):
    worker: str
    worker_id: int
    zone_code: str
    pos_x: float | None = None
    pos_y: float | None = None
    pos_z: float | None = None
    track_time: datetime


class PositionQuery(BaseModel):
    zone: str | None = None
    mine_id: int | None = None


class TrackUpdate(BaseModel):
    zone_code: str | None = None
    pos_x: float | None = None
    pos_y: float | None = None
    pos_z: float | None = None
    track_time: datetime | None = None
