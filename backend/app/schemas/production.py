"""生产调度 Schema"""
from datetime import date
from decimal import Decimal
from pydantic import BaseModel


class ProductionPlanCreate(BaseModel):
    mine_id: int
    plan_date: date
    plan_output: Decimal
    shift: str | None = None


class ProductionPlanOut(BaseModel):
    id: int
    mine_id: int
    plan_date: date
    plan_output: Decimal
    actual_output: Decimal
    shift: str | None = None
    status: int
    created_at: datetime


from datetime import datetime

class ProductionOutputOut(BaseModel):
    plan_date: date
    shift: str | None = None
    plan_output: Decimal
    actual_output: Decimal


class ProductionPlanUpdate(BaseModel):
    """实际产量与状态由进度引擎按天自动推进，不开放编辑"""
    mine_id: int | None = None
    plan_date: date | None = None
    plan_output: Decimal | None = None
    shift: str | None = None
