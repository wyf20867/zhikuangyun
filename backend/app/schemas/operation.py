"""无人化作业 Schema"""
from datetime import datetime
from pydantic import BaseModel


class OperationTaskCreate(BaseModel):
    mine_id: int
    task_type: str
    equipment_no: str | None = None
    route: str | None = None
    shift: str | None = None
    operator_id: int | None = None


class OperationTaskOut(BaseModel):
    id: int
    task_no: str
    mine_id: int
    task_type: str
    equipment_no: str | None = None
    route: str | None = None
    shift: str | None = None
    status: int
    operator_id: int | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None
    created_at: datetime


class OperationStatusUpdate(BaseModel):
    status: int


class OperationTaskUpdate(BaseModel):
    mine_id: int | None = None
    task_type: str | None = None
    equipment_no: str | None = None
    route: str | None = None
    shift: str | None = None
