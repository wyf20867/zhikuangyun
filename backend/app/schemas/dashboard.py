"""运营看板 Schema"""
from pydantic import BaseModel


class DashboardOverview(BaseModel):
    mine_name: str | None = None
    safety_days: int = 0
    total_workers_underground: int = 0
    active_tasks: int = 0
    today_plan_output: float = 0
    today_actual_output: float = 0
    pending_alerts: int = 0
    alert_trend: list[dict] = []
    output_trend: list[dict] = []
    alert_stat: list[dict] = []
