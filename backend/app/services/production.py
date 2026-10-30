"""产量计划进度引擎：完成率每天 +10%，实际产量按「当时计划产量的 10%/天」增量累加。"""
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.production import ProductionPlan

# 每天自动推进的完成率步长（%）
DAILY_RATE_STEP = 10


def apply_progress(plan: ProductionPlan, today: date | None = None) -> None:
    """计划进度引擎（增量累加式）：

    每经过一天，实际产量按「当时计划产量 × 10%」累加一天，封顶计划产量；
    修改计划产量只影响之后的每日增量，不回溯已累计的实际产量。
    状态自动流转：完成率 >= 100% → 已完成；= 0% → 待执行；其余 → 进行中。
    实际产量与状态均不允许人工修改，统一由本函数维护。
    """
    today = today or date.today()
    # 新记录 actual_output 尚未赋值，按 0 起算
    actual = plan.actual_output if plan.actual_output is not None else Decimal("0")
    base = plan.last_settle_date or (plan.created_at.date() if plan.created_at else today)
    days = max(0, (today - base).days)
    if days and plan.plan_output:
        step = plan.plan_output * Decimal(DAILY_RATE_STEP) / Decimal(100)
        actual = min(plan.plan_output, actual + step * days)
    plan.actual_output = actual.quantize(Decimal("0.01"))
    plan.last_settle_date = today
    rate = (actual / plan.plan_output * 100) if plan.plan_output else 0
    plan.status = 2 if rate >= 100 else (0 if rate <= 0 else 1)


def advance_plans(rows: list[ProductionPlan], db: Session) -> None:
    """对查询结果执行进度推进（惰性结算），有变化才写库"""
    changed = False
    for p in rows:
        before = (p.actual_output, p.status)
        apply_progress(p)
        if (p.actual_output, p.status) != before:
            changed = True
    if changed:
        db.commit()
